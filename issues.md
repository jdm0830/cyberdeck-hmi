# CyberDeckOS — Code Audit Issues

Audited: all files under `src/`, `tests/`, `Dockerfile`, `docker-compose.yaml`, `pyproject.toml`, `cyberdeck.yaml.example`, `e2e_config.yaml`, `e2e_test.py`.  
Issues are grouped by severity: **Bug** (runtime crash/incorrect behavior), **Logic** (wrong behavior, no crash), **Design** (architectural smell), **Test** (coverage/quality gap), **Docs/Config** (config or documentation problem).

---

## BUGS (will crash or produce wrong behavior at runtime)

### BUG-01 — `Toast` used in `menu.py` but never imported
**File:** `src/screens/menu.py:253–254`  
`_show_toast` calls `Toast.push(self, message, severity)` but `Toast` is never imported in the file. This raises `NameError: name 'Toast' is not defined` the first time any command completes, a background task finishes, or an internal action runs.

```python
# menu.py line 253 — Toast is undefined here
def _show_toast(self, message: str, severity: str = "info") -> None:
    Toast.push(self, message, severity)
```

**Fix:** Add `from ..widgets.menu_button import Toast` to `menu.py` imports, or replace with `self.app.notify(message)` (Textual's built-in notification API, which is already used in `terminal.py`).

---

### BUG-02 — `_navigate_into` / `_navigate_back` mutate `self.path` without triggering `watch_path`
**File:** `src/screens/menu.py:162–180`  
`self.path` is a `reactive[list[MenuItem]]`. Calling `.append()` or `.pop()` on the list mutates it in-place; Textual reactives only fire watchers when the attribute is **reassigned**. Therefore `watch_path` (which updates breadcrumbs and the back button) is never called on submenu navigation.

```python
def _navigate_into(self, item: MenuItem) -> None:
    self.path.append(item)          # in-place → watcher NOT triggered
    ...

def _navigate_back(self) -> None:
    self.path.pop()                 # in-place → watcher NOT triggered
    ...
```

**Fix:** Reassign the reactive after mutation:
```python
new_path = list(self.path)
new_path.append(item)
self.path = new_path
```

---

### BUG-03 — `MenuGrid.watch_items` rebuilds the grid but never re-renders column count
**File:** `src/widgets/menu_grid.py:66–81`  
`watch_items` removes children and re-mounts buttons, but it never reapplies `grid.styles.grid_size_columns = self.columns`. The grid will revert to whatever the default column count is after the DOM is rebuilt.

---

### BUG-04 — `TerminalScreen._launch_foreground` blocks the Textual event loop
**File:** `src/screens/terminal.py:76–97`  
`subprocess.call(...)` is synchronous and is called directly in `on_mount`, which runs on the Textual asyncio event loop thread. This freezes the entire TUI (no redraws, no input handling) for the entire duration of the child process.

The comment says "This is the simplest reliable approach", but it is blocking and will make the app appear crashed to the user. `app.suspend()` is called to hand off the terminal, but there is no guarantee `app.suspend()` exists in all Textual versions (it was added in 0.55+), and the call is not awaited (`suspend` in newer Textual is async).

**Fix:** Use `await self.app.run_worker(...)` or run the blocking call in a thread via `asyncio.get_event_loop().run_in_executor()`.

---

### BUG-05 — `LoginScreen._recompose_login` does not clear `password_value` when switching modes
**File:** `src/screens/login.py:163–171`  
When switching from password → PIN mode, `self.password_value` is not reset. If the user typed a partial password then switched to PIN, the stale partial string is still in memory. On a failed PIN attempt, the code resets `self.password_value = ""` only in `_try_auth`, but if the user switches back to password mode the display shows `""` while the field itself showed the partially typed value.

---

### BUG-06 — `LoaderScreen._finish` called twice if timer fires after `action_skip`
**File:** `src/screens/loader.py:138–143`  
`action_skip` calls `_finish()` directly. `_finish` calls `self.app.push_screen("login")`. However, the `set_timer` callback (`_finish`) is still pending; if the timer fires after the screen was already popped/replaced it will try to push `"login"` onto a dead screen, which can produce a Textual `ScreenError` or double-push.

**Fix:** Cancel the timer and the interval in `_finish` before navigating:
```python
def _finish(self) -> None:
    self._timer_handle.stop()
    self._interval_handle.stop()
    self.app.push_screen("login")
```
Store the handles returned by `set_interval` and `set_timer`.

---

### BUG-07 — `auth_service.py` records failure count incorrectly after lockout expires
**File:** `src/services/auth_service.py:185–198`  
`record_failure` reads the lockout file, increments `data["attempts"]`, and writes it back. After lockout expires, the `attempts` counter is **never reset**. So on the very next attempt after a successful lockout expiry, `data["attempts"]` is already at `max_attempts` (e.g. 3), and the next failure immediately writes a new `timestamp` and locks out again with only 1 new failure. This means after the first lockout expires, any single wrong guess causes immediate re-lockout.

**Fix:** In `is_locked_out`, when lockout has expired, also call `record_success()` (or clear the file) to reset the counter.

---

### BUG-08 — `ProcessRunner.run` returns `returncode or 0` masking negative exit codes
**File:** `src/services/process_runner.py:128`  
```python
returncode=returncode or 0,
```
If a process exits with code `0`, `returncode or 0` is fine. But if it exits with code `-2` (SIGINT) or any other falsy-ish value this coercion is harmless. However, if `proc.returncode` is `None` (which can happen if `proc.wait()` was not called before reading it), `None or 0` silently returns `0`, hiding that the process state is unknown. This can make `_run_command_async` in `menu.py` incorrectly show "Completed" for a process that never actually finished.

**Fix:** Use `returncode if returncode is not None else -1` instead of `returncode or 0`.

---

### BUG-09 — `OnScreenKeyboard.watch_layout` passes a generator to `container.mount`
**File:** `src/widgets/onscreen_keyboard.py:128–133`  
```python
def watch_layout(self) -> None:
    container = self.query_one("#osk-rows", Vertical)
    container.remove_children()
    for widget in self._build_rows():   # ← iterates generator
        container.mount(widget)
```
`_build_rows` is a generator that uses `with Horizontal(...) as ctx: yield Button(...)`. When iterated outside of a `compose` context, the `with` block for `Horizontal` will not correctly wire child–parent relationships because Textual's compose context manager is not active. The buttons will be mounted but the `Horizontal` rows may not be. This is a subtle but real issue.

---

### BUG-10 — `e2e_test.py` pushes `"menu"` over the loader, leaving two screens on the stack
**File:** `e2e_test.py:18`  
`app.push_screen("menu")` is called while `"loader"` is the active screen (it was pushed in `on_mount`). This leaves the loader on the stack underneath menu. Any `pop_screen()` from menu will return to loader rather than exiting. This is a test-only issue, but it tests an incorrect state and will give false confidence.

---

## LOGIC ISSUES (wrong behavior, no crash)

### LOGIC-01 — `LoginScreen` label always says "Enter PIN" in password mode
**File:** `src/screens/login.py:175`  
`_compose_login_children` always yields `Static("Enter PIN", ...)` regardless of `self.method`. In password mode the heading is wrong.  
*(This is also documented in `GAPS.md` — Gap 3.)*

---

### LOGIC-02 — `KeyboardScreen` is registered but unreachable
**File:** `src/app.py:59`, `src/screens/keyboard.py`  
`KeyboardScreen` is installed as `"keyboard"` but nothing in the app ever calls `push_screen("keyboard")`. The screen is completely dead code. It also creates a second independent `FileHashBackend`, so lockout state is tracked in two separate objects (one in `LoginScreen`, one in `KeyboardScreen`), which could desynchronize attempt counts.  
*(Also documented in `GAPS.md` — Gap 2.)*

---

### LOGIC-03 — `config_path_resolver` is imported in `app.py` but never called
**File:** `src/app.py:11`, `src/config.py:100–120`  
`config_path_resolver` is imported from `config.py` but `CyberDeckApp.__init__` takes `config_path` as a direct parameter. The resolver is never invoked, making the XDG path resolution logic dead code. The default path in `main.py` is hardcoded as `/etc/cyberdeck/cyberdeck.yaml` rather than using the resolver.

---

### LOGIC-04 — `DisplayConfig` uses `alias` for fields but the model does not enable `populate_by_name`
**File:** `src/models.py:47–48`  
```python
resolution_width: int = Field(default=480, alias="width")
resolution_height: int = Field(default=320, alias="height")
```
In Pydantic v2, when a field has an alias, it can only be set via the alias unless `model_config = ConfigDict(populate_by_name=True)` is set. Creating `DisplayConfig(resolution_width=800)` will silently use the default (480) instead of 800, and `DisplayConfig(width=800)` is the only way to override it. The `Config` model also doesn't set `populate_by_name=True`, so any code creating `DisplayConfig` by Python field name (e.g. in tests) gets silently-wrong defaults.

**Test that exposes this:**  
`test_models.py:TestConfigDefaults.test_display_defaults` passes the resolution via the default, so it doesn't catch the aliasing bug.

---

### LOGIC-05 — `KeyboardConfig` has the same alias problem
**File:** `src/models.py:125`  
```python
is_floating: bool = Field(default=True, alias="float")
```
Same Pydantic v2 `populate_by_name` issue as LOGIC-04.

---

### LOGIC-06 — `auth_service` lockout check doesn't account for the case where `attempts < max_attempts` but a `timestamp` was written
**File:** `src/services/auth_service.py:172–183`  
`is_locked_out` only checks if `data` is non-empty and a `timestamp` key exists. It doesn't check whether `attempts >= max_attempts`. If a `timestamp` was written for any other reason (e.g. partial file corruption that left a `timestamp` key), any subsequent auth attempt would be treated as locked out.

---

### LOGIC-07 — `MenuScreen._handle_internal` with `action="logout"` pushes login rather than replacing it
**File:** `src/screens/menu.py:249`  
```python
self.app.push_screen("login")
```
This pushes login onto the stack **above** menu. Pressing Back in login would return to menu. The correct behavior for logout is `self.app.switch_screen("login")` or to pop all the way back to login.

---

### LOGIC-08 — `LoaderScreen` progress bar uses the wrong widget
**File:** `src/screens/loader.py:119–121, 131–134`  
The progress bar `Static` has id `#progress-bar` but in `_tick_progress` it's queried and updated:
```python
bar = self.query_one("#progress-bar", Static)
bar.update("█" * width + "░" * (30 - width))
```
The progress bar widget is rendered inside a `Center` container and has no fixed width — `width: 60%` is in the CSS for `#progress-bar` but the `Static` itself uses `width: auto`. The character-based progress bar will not align with the visual container width at all screen sizes. The design intention of `#progress-fill` in the CSS (which targets a second element that doesn't exist) suggests the original design intended two nested widgets.

---

### LOGIC-09 — `TouchDebouncer` is never integrated into the app
**File:** `src/services/touch_debounce.py`, `src/app.py`  
`TouchDebouncer` is a well-implemented service but it is never instantiated or wired into any screen or the app. All touch events go unfiltered through Textual's default mouse handling. On a resistive screen this means spurious double-taps, accidental long-presses, and unfiltered bounces will trigger actions.

---

### LOGIC-10 — `watch_config` in `config.py` is never started
**File:** `src/config.py:48–97`, `src/app.py`  
The hot-reload watcher is implemented but never called. The `reload_config` internal action in `menu.py` shows a toast but does not actually reload anything.

---

### LOGIC-11 — `MenuScreen.current_items` reactive is set in `__init__` before `super().__init__()`
**File:** `src/screens/menu.py:80`  
```python
super().__init__(**kwargs)
self.current_items = self._root_items  # ← after super, fine
```
Actually the assignment happens after `super().__init__()`, which is correct. However, the `path` reactive is initialized as `[]` (the class-level default) and then `_navigate_into` appends to it directly. Because `reactive([])` uses the same list object as a mutable default, multiple instances of `MenuScreen` would share the same list. This is a class-level mutable default problem.

**Fix:** Use `reactive(default=[])` does create a new list per instance in Textual, but the in-place mutation in BUG-02 means the reactive never fires anyway. Both issues need fixing together.

---

### LOGIC-12 — `ScrollIndicator._render` is not the Textual render API
**File:** `src/widgets/menu_button.py:114–122`  
`ScrollIndicator` defines `_render(self)` (private, non-standard) and calls `self.render_str(text)`. Textual widgets use `render(self) -> RenderableType` (no underscore) as the rendering hook. The `_render` method will never be called by Textual. The widget will always display nothing.

**Fix:** Rename to `render(self)` and return a `Text` or string directly, or mount a `Static` child that is updated in `watch_show_up` / `watch_show_down`.

---

### LOGIC-13 — `_show_toast` in `menu.py` mounts toast on `self` (the Screen), which may be occluded
**File:** `src/screens/menu.py:253–254`  
Even if the `Toast` import is fixed (BUG-01), `Toast.push(self, message, severity)` mounts the toast on the `MenuScreen` widget. If a `ConfirmScreen` or `TerminalScreen` is overlaid on top, the toast will be hidden underneath it. Textual's `app.notify()` (used in `terminal.py`) is the correct API for global overlays.

---

## DESIGN ISSUES (architectural smells)

### DESIGN-01 — Two separate `FileHashBackend` instances; shared lockout state on disk but separate attempt counters in-memory
**File:** `src/screens/login.py:77–80`, `src/screens/keyboard.py:55–58`  
Both screens create their own `FileHashBackend`. Because the lockout state is stored in a file, both instances share the lockout file — but if in the future any in-memory caching is added to the backend, the two instances will diverge. The cleaner design is to create a single backend instance in `app.py` and pass it to screens that need it.

---

### DESIGN-02 — `TerminalScreen` uses `shell=True` with a raw command string
**File:** `src/screens/terminal.py:87–92`  
```python
returncode = subprocess.call(self.command, shell=True, ...)
```
`ProcessRunner.run` correctly uses `shlex.split` and passes a list to avoid shell injection. `TerminalScreen` bypasses this by using `shell=True` with the raw string, reintroducing the shell injection risk for any command that contains user-controlled input (e.g. env vars that expand). The `env` dict from YAML is passed directly, which is safe, but the `command` string from YAML is not sanitized.

---

### DESIGN-03 — `MenuButton` adds no value over `Button`
**File:** `src/widgets/menu_button.py:13–36`  
`MenuButton` subclasses `Button` but adds nothing — no new properties, no new methods, no different defaults. It is used throughout for semantic clarity, which is fine, but the `variant` parameter defaults to `"default"` (same as `Button`), so there is no behavioral difference. The TCSS in `theme.py` targets `MenuButton` by class name, which is the main reason to keep the subclass. If that's the only reason, a comment documenting this intent would prevent future "this adds nothing, let me delete it" refactors.

---

### DESIGN-04 — `f-strings` with no interpolation in `terminal.py`
**File:** `src/screens/terminal.py:120–122`  
```python
self.app.notify(f"Process exited successfully")
```
The f-prefix is redundant (no `{}` interpolation). Minor, but triggers Ruff's `F541` rule.

---

### DESIGN-05 — `asyncio.create_task` called from synchronous context in `menu.py`
**File:** `src/screens/menu.py:216, 225`  
```python
import asyncio
asyncio.create_task(self._runner.run_detached(...))
```
`asyncio.create_task` requires a running event loop. In a Textual app this should work, but the proper pattern is `self.run_worker(coroutine)` (Textual's worker API) which handles exceptions, cancellation, and reporting back to the UI thread safely. Using bare `create_task` means exceptions in the coroutine are silently lost.

---

### DESIGN-06 — `_default_ascii` in `loader.py` has trailing whitespace on every line
**File:** `src/screens/loader.py:103–109`  
The default ASCII art strings contain trailing spaces (e.g., `"   /          \\       \n"`). These will render as blank characters on screen and could affect the layout of centered containers. Not a bug but a quality issue.

---

### DESIGN-07 — No `login.enabled: false` bypass in the app flow
**File:** `src/app.py:56–62`  
The config has `login.enabled` (in `AuthConfig`), and the `e2e_config.yaml` sets it to `false`. But `on_mount` always installs and always pushes the loader → login path without checking `login.enabled`. The user would need to either always go through login or manually bypass it (as the e2e test does with an extra `push_screen("menu")`).

---

### DESIGN-08 — `Dockerfile` does not copy source code; relies on volume mount for production use
**File:** `Dockerfile:21–24`  
The Dockerfile installs dependencies in editable mode (`pip install -e .`) but only `COPY pyproject.toml README.md ./` without copying `src/`. The `CMD` will fail if the container is run without the volume mount. This is fine for development but makes the image non-standalone. A production image should `COPY src/ ./src/` before the editable install.

---

### DESIGN-09 — `watch_config` polling interval is 1 second, could conflict with the Textual event loop
**File:** `src/config.py:97`  
The `watch_config` coroutine uses `asyncio.sleep(1)`. If this task is created on the Textual event loop it will compete with UI events. It should be run as a Textual `Worker` (background thread or asyncio task managed by the app lifecycle). Since it's never called, this is theoretical, but important for when it is wired up.

---

## TEST ISSUES

### TEST-01 — No integration tests for screen transitions
*(Documented in `GAPS.md` — Gap 1)*  
There are no tests exercising `push_screen`, `pop_screen`, `dismiss`, or any reactive that drives navigation. The smoke tests only check `__init__` and the presence of a `compose` attribute.

---

### TEST-02 — `test_screens_smoke.py` accesses private attributes
**File:** `tests/test_screens_smoke.py:32–33`  
```python
assert s._title_text == "Reboot?"
assert s._message_text == "Shut down?"
```
These are implementation details, not the public API. If the attribute names change, the tests break without indicating a real regression.

---

### TEST-03 — `test_process_runner.py:test_run_nonexistent_command` expects `FileNotFoundError` but `shlex.split` may fail differently
**File:** `tests/test_process_runner.py:28–30`  
If the command string itself is malformed (e.g. has unmatched quotes), `shlex.split` raises `ValueError`, not `FileNotFoundError`. The test is correct for `/nonexistent/bin/foo` but the runner provides no handling for `shlex.split` failures in general.

---

### TEST-04 — `test_touch_debounce.py` has an off-by-one on the bounce filter test
**File:** `tests/test_touch_debounce.py:17–19`  
```python
g = debouncer.on_mouse_up(0, 0, 1, 1.0)  # 1ms < 50ms debounce
assert g is None
```
The comment says "1ms" but the timestamp value is `1.0` and `_start_time` is `0.0`, so `elapsed = 1.0`. The debounce threshold `DEBOUNCE_MS = 50`. This means `1.0 < 50` — so yes, it's bounced, but the test description is slightly misleading (1.0ms vs 1.0 — units are not enforced by the type system; the debouncer assumes the caller passes consistent units).

---

### TEST-05 — Missing tests for `theme.py`
There are no tests for `generate_tcss`. Generating CSS from a `ThemeConfig` with edge-case values (e.g. `border_style="none"`, `button.padding=[0]`, very long color strings) is not covered.

---

### TEST-06 — Missing tests for `config.py` hot-reload watcher
`watch_config` has no test coverage at all.

---

### TEST-07 — `test_models.py` has a typo in a comment
**File:** `tests/test_models.py:83`  
```python
"""Colmants: Pydantic does not validate hex by default..."""
```
"Colmants" → "Comments".

---

## CONFIG / DOCS ISSUES

### CONFIG-01 — `cyberdeck.yaml.example` missing `global` section
**File:** `cyberdeck.yaml.example`  
The example config has no `global:` section, so users won't know about `global.env`, `global.working_directory`, or `global.on_launch`. The PLAN.md describes these as important features.

---

### CONFIG-02 — `cyberdeck.yaml.example` missing `keyboard` section
**File:** `cyberdeck.yaml.example`  
No `keyboard:` stanza, so users can't configure the on-screen keyboard layout from the example.

---

### CONFIG-03 — `e2e_test.py` is not in `tests/` and not discovered by pytest
**File:** `e2e_test.py` (project root)  
`pyproject.toml` sets `testpaths = ["tests"]`, so `e2e_test.py` is never run by `pytest tests/ -v`. It can only be run manually as a script. Either move it into `tests/` or add the root to `testpaths`.

---

### CONFIG-04 — `python-dotenv` listed in `PLAN.md` as a dependency but absent from `pyproject.toml`
**File:** `PLAN.md:57`, `pyproject.toml`  
The plan lists `python-dotenv >= 1.0` as a dependency but it's not in `pyproject.toml`. This is either intentional (feature cut) or an oversight.

---

### CONFIG-05 — `docker-compose.yaml` has no `TERM` environment variable for the test service
**File:** `docker-compose.yaml:17–26`  
The `dev` service sets `DISPLAY` for X11 passthrough. The `test` service sets neither `DISPLAY` nor `TERM`. Tests that import Textual may fail if `TERM` is unset in the container environment (Textual needs a terminal type to initialize its renderer).

---

### CONFIG-06 — Entry point in `pyproject.toml` is `src.main:main` but the package layout uses a `src/` prefix
**File:** `pyproject.toml:41`  
```toml
cyberdeckos = "src.main:main"
```
When installed as a wheel, `src` is the top-level package (per `packages = ["src"]`), so `src.main:main` is correct. However, when running from the repo root without installation, `python -m src.main` also works. The naming is slightly unconventional; typically the package would be named `cyberdeckos` and the script `cyberdeckos.main:main`. This is cosmetic but could confuse contributors.

---

## SUMMARY TABLE

| ID | Severity | File(s) | One-Line Description |
|----|----------|---------|----------------------|
| BUG-01 | **Critical** | `screens/menu.py:253` | `Toast` is used but not imported → `NameError` |
| BUG-02 | **Critical** | `screens/menu.py:164,173` | In-place list mutation on `path` reactive → `watch_path` never fires |
| BUG-03 | **High** | `widgets/menu_grid.py:66-81` | `watch_items` doesn't restore column count after rebuild |
| BUG-04 | **High** | `screens/terminal.py:76-97` | Synchronous `subprocess.call` blocks Textual event loop |
| BUG-05 | **Medium** | `screens/login.py:163-171` | `password_value` not cleared on mode switch |
| BUG-06 | **Medium** | `screens/loader.py:138-143` | Timer still fires after `action_skip`; double `push_screen` |
| BUG-07 | **High** | `services/auth_service.py:185-198` | Attempt counter not reset after lockout expiry → instant re-lockout |
| BUG-08 | **Medium** | `services/process_runner.py:128` | `returncode or 0` hides `None` returncode |
| BUG-09 | **Medium** | `widgets/onscreen_keyboard.py:128-133` | `watch_layout` iterates generator outside compose context |
| BUG-10 | **Low** | `e2e_test.py:18` | E2E test pushes menu over loader; tests incorrect stack state |
| LOGIC-01 | **High** | `screens/login.py:175` | Label always says "Enter PIN" even in password mode |
| LOGIC-02 | **High** | `app.py:59`, `screens/keyboard.py` | `KeyboardScreen` installed but unreachable; duplicate auth backend |
| LOGIC-03 | **Medium** | `app.py:11`, `config.py:100` | `config_path_resolver` imported but never called |
| LOGIC-04 | **High** | `models.py:47-48` | `DisplayConfig` aliases without `populate_by_name`; field name broken in Python |
| LOGIC-05 | **Medium** | `models.py:125` | `KeyboardConfig.is_floating` same alias issue |
| LOGIC-06 | **Medium** | `services/auth_service.py:172-183` | Lockout check doesn't verify `attempts >= max_attempts` |
| LOGIC-07 | **Medium** | `screens/menu.py:249` | Logout pushes login; Back would return to menu |
| LOGIC-08 | **Low** | `screens/loader.py:131-134` | Character-based progress bar won't respect CSS width |
| LOGIC-09 | **High** | `services/touch_debounce.py` | `TouchDebouncer` is fully implemented but never integrated |
| LOGIC-10 | **Medium** | `config.py:48-97` | Hot-reload watcher never started; `reload_config` action is a no-op |
| LOGIC-11 | **Medium** | `screens/menu.py:80` | Class-level mutable default for `path` reactive |
| LOGIC-12 | **High** | `widgets/menu_button.py:114` | `_render` is never called by Textual; `ScrollIndicator` always blank |
| LOGIC-13 | **Medium** | `screens/menu.py:253` | Even if imported, `Toast` mounted on screen may be hidden under modals |
| DESIGN-01 | **Medium** | `screens/login.py`, `screens/keyboard.py` | Two independent `FileHashBackend` instances |
| DESIGN-02 | **Medium** | `screens/terminal.py:87` | `shell=True` with raw string reintroduces injection risk |
| DESIGN-03 | **Low** | `widgets/menu_button.py:13` | `MenuButton` subclass adds nothing; intent undocumented |
| DESIGN-04 | **Low** | `screens/terminal.py:120` | Redundant f-string prefix (no interpolation) |
| DESIGN-05 | **Medium** | `screens/menu.py:216,225` | `asyncio.create_task` used instead of Textual `run_worker` |
| DESIGN-06 | **Low** | `screens/loader.py:103-109` | Default ASCII art has trailing whitespace on every line |
| DESIGN-07 | **Medium** | `app.py:56-62` | `login.enabled: false` is not respected; always shows login flow |
| DESIGN-08 | **Low** | `Dockerfile` | Image not self-contained; requires volume mount to run |
| DESIGN-09 | **Low** | `config.py:97` | `watch_config` not integrated with Textual worker lifecycle |
| TEST-01 | **High** | `tests/` | No integration tests for screen transitions |
| TEST-02 | **Low** | `tests/test_screens_smoke.py:32` | Tests access private attributes |
| TEST-03 | **Low** | `tests/test_process_runner.py:28` | `shlex` error not handled or tested |
| TEST-04 | **Low** | `tests/test_touch_debounce.py:18` | Bounce filter test comment is misleading |
| TEST-05 | **Medium** | `tests/` | No tests for `theme.py` |
| TEST-06 | **Medium** | `tests/` | No tests for `watch_config` |
| TEST-07 | **Low** | `tests/test_models.py:83` | Typo "Colmants" in docstring |
| CONFIG-01 | **Low** | `cyberdeck.yaml.example` | Missing `global:` section |
| CONFIG-02 | **Low** | `cyberdeck.yaml.example` | Missing `keyboard:` section |
| CONFIG-03 | **Medium** | `e2e_test.py` | E2E test not under `tests/`; not run by `pytest` |
| CONFIG-04 | **Low** | `pyproject.toml` | `python-dotenv` in plan but not in dependencies |
| CONFIG-05 | **Low** | `docker-compose.yaml` | `test` service missing `TERM` env var |
| CONFIG-06 | **Low** | `pyproject.toml:41` | Entry point convention is non-standard |
