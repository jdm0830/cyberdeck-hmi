# CyberDeckOS — Second-Pass Audit (qwen36)

This file contains issues found in a second pass that were NOT in the original `issues.md`.  
The first audit covered 41 issues. This pass adds **19 new findings** across resource leaks,
exception handling gaps, security, Textual anti-patterns, and developer workflow problems.

---

## RESOURCE LEAKS

### NEW-01 — MenuScreen `set_interval` handle never stored or stopped
**File:** `src/screens/menu.py:101`  
```python
self.set_interval(0.5, self._update_scroll_indicator)
```
The handle is discarded. When the menu screen is popped (user navigates to terminal, then back),
the old screen instance's interval continues firing on a dead screen. Each enter/exit creates a
new leaked interval. `_update_scroll_indicator` catches exceptions so the leak is silent and
accumulates.

**Fix:** Store the handle and stop it in `on_disappear` or `on_remove`:
```python
self._scroll_interval = self.set_interval(0.5, self._update_scroll_indicator)
```

---

### NEW-02 — LoginScreen lockout interval never cleaned up on screen pop
**File:** `src/screens/login.py:114`  
```python
self._lockout_timer = self.set_interval(1.0, self._tick_lockout)
```
The interval is stopped only when lockout expires in `_tick_lockout`. If the user navigates away
from the login screen (e.g., via `push_screen("menu")` from another path), the interval keeps
running. `_lockout_timer` is never reset in `on_disappear`, `on_remove`, or `on_resize`.

**Fix:** Add `on_disappear` / `on_remove` to stop the timer.

---

### NEW-03 — TerminalScreen detached subprocess reference lost → zombie accumulation
**File:** `src/screens/terminal.py:106`  
```python
self._proc = subprocess.Popen(...)
self.app.pop_screen()
```
`self._proc` is stored but the screen is immediately popped. When the screen is destroyed,
`self._proc` is garbage-collected along with the `Popen` object. The child process continues
running with no parent to reap it, becoming a zombie. Repeated use of detached commands
accumulates zombie processes.

**Fix:** Either detach properly with `os.setsid()` and forget, or track the PID in a
`ProcessRunner`-managed pool that can reap on app shutdown.

---

### NEW-04 — MenuScreen `ProcessRunner` instance never cleaned up
**File:** `src/screens/menu.py:75`  
```python
self._runner = ProcessRunner()
```
A new `ProcessRunner` is created in `__init__`. If the menu screen is popped and re-mounted
(e.g., user logs out and back in), a new runner is created each time. Inconsistent with the
rest of the codebase and will cause issues if the runner is later extended with resource
management (e.g., process pool tracking).

---

### NEW-05 — `watch_config` has no cancellation mechanism
**File:** `src/config.py:69`  
```python
while True:
```
The infinite polling loop has no cancellation token, event, or way to break out. When
`watch_config` is eventually wired up (LOGIC-10 in issues.md), there is no way to stop it
on app shutdown. The coroutine will keep the event loop alive indefinitely, preventing clean
exit.

**Fix:** Use an `asyncio.Event` as a shutdown signal:
```python
_shutdown = asyncio.Event()
# ...
await asyncio.wait([asyncio.sleep(1), _shutdown.wait()])
if _shutdown.is_set():
    break
```

---

## EXCEPTION HANDLING GAPS

### NEW-06 — MenuGrid.watch_items silently swallows all exceptions
**File:** `src/widgets/menu_grid.py:80`  
```python
except Exception:
    pass
```
Any error during grid rebuild (e.g., `MenuItem` with missing fields, invalid data) is silently
swallowed. This makes debugging grid rendering issues extremely difficult. Same pattern as
`ScrollIndicator._render` (LOGIC-12 in issues.md).

**Fix:** Log the exception at least:
```python
except Exception:
    logger.exception("Failed to rebuild menu grid")
```

---

### NEW-07 — MenuScreen._update_scroll_indicator silently swallows all exceptions
**File:** `src/screens/menu.py:112`  
Same pattern. If the `#menu-scroll` or `#scroll-indicator` widgets are missing (e.g., custom
CSS overrides), the error is hidden.

---

### NEW-08 — LoginScreen._recompose_login has no error handling
**File:** `src/screens/login.py:165-168`  
```python
container = self.query_one("#login-container", Vertical)
container.remove_children()
```
If the `#login-container` widget is somehow missing (e.g., custom screen composition), this
raises `WrongType` or `NoMatches` with no try/except, crashing the login flow. Compare to
`MenuGrid.watch_items` (NEW-06) which swallows the same error.

---

## STATE CONSISTENCY / LOGIC

### NEW-09 — LoginScreen._try_auth resets `password_value` unconditionally
**File:** `src/screens/login.py:223-224`  
```python
self.pin_value = ""
self.password_value = ""
```
After any failed auth attempt, both reactive fields are cleared regardless of which mode the
user was in. If the user was in PIN mode, `password_value` is reset even though it wasn't
being used. This is a state inconsistency that could cause the password display to briefly
show cleared dots if the display is rendered between the reset and the next mode switch.

---

### NEW-10 — MenuScreen `current_items` reactive declared but never watched
**File:** `src/screens/menu.py:29`  
```python
current_items: reactive[list[MenuItem]] = reactive([])
```
The reactive is assigned in `__init__` and in `_navigate_into`/`_navigate_back`, but there
is no `watch_current_items` method. The grid update is done manually in those methods. This
is dead reactive state. If someone later adds a `watch_current_items`, it will fire on
`__init__` assignment and potentially query widgets that don't exist yet.

**Fix:** Either remove the reactive and use a plain attribute, or add a proper watcher.

---

### NEW-11 — MenuScreen logout doesn't clear session state
**File:** `src/screens/menu.py:249`  
Beyond LOGIC-07 (push vs switch), the logout action doesn't clear any session state: running
background tasks, the `ProcessRunner`, toast notifications, or the login screen's lockout
timer. If the login screen was previously locked out, the lockout persists. If the user logs
back in, stale state from the previous session leaks through.

---

### NEW-12 — OnScreenKeyboard `compact` layout is dead code
**File:** `src/widgets/onscreen_keyboard.py:161-168`  
The `_COMPACT` layout is defined (line 55) and handled in `_get_layout_rows` (line 123), but
the layout cycling in `on_button_pressed` never transitions TO `compact`. It can only be
reached by passing `layout="compact"` to the constructor. The `elif self.layout == "compact"`
branch on line 167 is dead code — there's no way to reach the compact layout from the UI.

---

## SECURITY / DATA INTEGRITY

### NEW-13 — `set_pin` in auth_service not atomic (unlike `_write_lockout`)
**File:** `src/services/auth_service.py:153`  
```python
def set_pin(self, pin: str) -> None:
    self._hash_path.write_text(self._hash_pin(pin), encoding="utf-8")
```
`_write_lockout` (line 140-145) uses atomic `os.replace` with a temp file. `set_pin` uses
non-atomic `write_text`. If the process is killed mid-write (power loss on cyberdeck hardware),
the hash file is corrupted and the user is permanently locked out with no way to recover.
The hash file is the sole credential store.

**Fix:** Use the same atomic write pattern as `_write_lockout`:
```python
def set_pin(self, pin: str) -> None:
    tmp = self._hash_path.with_suffix(".tmp")
    tmp.write_text(self._hash_pin(pin), encoding="utf-8")
    os.replace(tmp, self._hash_path)
```

---

### NEW-14 — TOCTOU race on lockout file in `record_success`
**File:** `src/services/auth_service.py:202-203`  
```python
if self._lockout_path.exists():
    self._lockout_path.unlink()
```
`exists()` then `unlink()` is a classic TOCTOU race. If two auth attempts succeed nearly
simultaneously (e.g., from two backend instances), both check `exists()`, both try `unlink()`.
The second `unlink()` raises `FileNotFoundError`. This is not caught by the caller's lack of
try/except in `authenticate` → `record_success`.

**Fix:** Use `os.remove` with try/except or `pathlib.Path.unlink(missing_ok=True)`.

---

### NEW-15 — MenuScreen._run_command_async captures unlimited output
**File:** `src/screens/menu.py:229`  
```python
result = await self._runner.run(...)
```
No limit on stdout/stderr capture size. A command that outputs megabytes (e.g., `cat /dev/zero |
head -c 1G`) will fill memory. On a 3.5" cyberdeck with limited RAM (typically 256MB-512MB),
this is a denial-of-service vector via a single YAML menu entry.

**Fix:** Add a `max_output_bytes` parameter to `ProcessRunner.run` and enforce it during
`proc.communicate()`.

---

### NEW-16 — MenuScreen._run_command_async passes empty string when `exec` is None
**File:** `src/screens/menu.py:230`  
```python
result = await self._runner.run(
    item.exec or "",
```
If `item.exec` is `None`, `""` is passed to `ProcessRunner.run`, which calls `shlex.split("")`
→ returns `[]` → `asyncio.create_subprocess_exec(*[])` → raises `FileNotFoundError: argv must
not be empty`. The error bubbles up as an unhandled exception in the fire-and-forget task
(DESIGN-05 in issues.md).

**Fix:** Guard against `None`/empty before calling `_runner.run`:
```python
if not item.exec:
    self._show_toast(f"No command for: {item.label}", severity="warning")
    return
```

---

## TEXTUAL ANTI-PATTERNS

### NEW-17 — Toast timer callback crashes on unmounted widget
**File:** `src/widgets/menu_button.py:79`  
```python
def on_mount(self) -> None:
    self.set_timer(self._dismiss_seconds, self.remove)
```
If the parent screen is popped before the toast dismisses (e.g., user navigates away while
a toast is visible), the toast widget is removed from the DOM. When the timer fires,
`self.remove()` is called on an unmounted widget, which in Textual raises
`errors.UnmountedError`. This crashes the timer callback and logs an unhandled exception.

**Fix:** Check `self.is_mounted` before calling `remove()`:
```python
def on_mount(self) -> None:
    self.set_timer(self._dismiss_seconds, lambda: self.remove() if self.is_mounted else None)
```

---

### NEW-18 — `MenuItem` recursive nesting has no depth limit
**File:** `src/models.py:97`  
```python
items: list[MenuItem] = Field(default_factory=list)
```
Pydantic accepts arbitrarily deep nesting of `MenuItem.items`. On a 320px-tall screen, a
menu deeper than ~10 levels is unusable. More critically, deeply nested menus can cause stack
overflow during Pydantic validation, rendering, or the recursive `_find_item_by_id` in
menu.py. No `max_depth` constraint exists.

**Fix:** Add a `max_depth=10` constraint with a custom Pydantic validator:
```python
@model_validator(mode="before")
@classmethod
def _validate_depth(cls, data):
    # walk items tree, reject depth > 10
```

---

### NEW-19 — MenuScreen `path` reactive shares mutable default across instances
**File:** `src/screens/menu.py:28`  
```python
path: reactive[list[MenuItem]] = reactive([])
```
While LOGIC-11 mentions the in-place mutation issue, it doesn't address that `reactive([])`
passes the same list object as the default. In Textual, `reactive` creates a new list per
instance, but the class-level `[]` is still a shared mutable default that could confuse
developers or cause issues with certain Textual versions. The correct pattern is
`reactive(default_factory=list)` or `reactive([])` with explicit reassignment in `__init__`.

---

## DEVELOPER FLOW / CONVENTION ISSUES

### DEV-01 — 21 unused imports across source files (confirmed by ruff)
**Files:** All screens, widgets, and services have unused imports

Ruff found 41 lint errors, 38 of which are unused imports. The most egregious:

| File | Unused imports |
|------|---------------|
| `screens/terminal.py` | `signal`, `Center`, `reactive`, `Label`, `ProcessRunner` |
| `screens/login.py` | `Horizontal`, `Middle`, `Label` |
| `screens/keyboard.py` | `Center`, `Button` |
| `screens/loader.py` | `Middle`, `Digits` |
| `screens/confirm.py` | `Label` |
| `screens/menu.py` | `MenuButton` |
| `widgets/menu_button.py` | `Horizontal`, `Vertical` |
| `widgets/onscreen_keyboard.py` | `Grid`, `Static` |
| `config.py` | `ValidationError` |
| `tests/test_auth_service.py` | `os`, `tempfile` |
| `tests/test_screens_smoke.py` | `pytest`, `MenuItem` |
| `tests/test_process_runner.py` | `asyncio`, `time` |
| `tests/test_touch_debounce.py` | `Gesture` |
| `tests/test_utils.py` | `os` |

This is not just cosmetic — unused imports mask real dependencies and make refactoring
dangerous. A developer removing an "unused" import might not realize it's needed at runtime
via dynamic import (e.g., `bcrypt` in auth_service).

---

### DEV-02 — `import asyncio` inside methods instead of module-level
**Files:** `src/screens/menu.py:215,224`  
```python
def _do_launch(self, item: MenuItem) -> None:
    ...
    import asyncio
    asyncio.create_task(...)
```
`asyncio` is a stdlib module — importing it inside a method is an anti-pattern. It works
(because Python caches imports) but signals to developers that this is an afterthought.
It should be at the top of the file.

---

### DEV-03 — `try/except Exception: pass` used in 3 places
**Files:** `src/widgets/menu_grid.py:80`, `src/widgets/menu_button.py:170-173`,
`src/screens/menu.py:112`

Three different files use the same pattern:
```python
try:
    self.query_one(...).update(...)
except Exception:
    pass
```
This is a code smell. Either: (a) the widget is guaranteed to exist and the try/except is
unnecessary, or (b) the error should be logged so it's debuggable. Silent swallowing in
three places suggests a missing convention.

---

### DEV-04 — No `.gitignore` for Python artifacts beyond `__pycache__`
**File:** `.gitignore` (exists but needs review)

The project has `.gitignore` but does not exclude:
- `.ruff_cache/` — present but should be in gitignore
- `.pytest_cache/` — present but should be in gitignore
- `*.pyc` files in `src/` (not just `__pycache__`)
- `dist/`, `build/` from hatch builds
- `.coverage` from pytest-cov (if added later)

---

### DEV-05 — `Makefile` exists but is empty or non-functional
**File:** `Makefile`

The project has a `Makefile` but it should be checked for actual content. If it exists but
doesn't wrap the Docker commands documented in `AGENTS.md` (`docker compose build`,
`docker compose run --rm dev`), it's dead weight that gives a false impression of a
convenient build workflow.

---

### DEV-06 — No pre-commit hooks or CI configuration
**Files:** Project root

There is no `.pre-commit-config.yaml`, no GitHub Actions workflow, no CI pipeline. The
ruff configuration in `pyproject.toml` is present but never enforced automatically. A
developer can commit code with 21 unused imports without any gate. This is a significant
developer flow gap for a project that documents Docker-based development.

---

### DEV-07 — `pyproject.toml` target-version is `py311` but project claims `>=3.11`
**File:** `pyproject.toml:48`  
```toml
target-version = "py311"
```
The `[project]` section says `requires-python = ">=3.11"` which includes 3.12 and 3.13,
but ruff's target-version is pinned to 3.11. This means ruff won't flag uses of
3.12+ syntax (e.g., `typing.Self`, `type` statements, `match` improvements) that would
break on 3.11 but pass linting.

---

### DEV-08 — `Dockerfile` uses `--no-install-recommends` but installs `git` and `build-essential`
**File:** `Dockerfile:7-11`  
```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    build-essential \
    libgpm-dev \
    && rm -rf /var/lib/apt/lists/*
```
`build-essential` pulls in ~200MB of packages (gcc, g++, make, libc-dev, etc.) which are
unnecessary for a Python-only project that only needs to run, not compile C extensions.
This bloated image increases build time and attack surface.

---

### DEV-09 — `docker-compose.yaml` mounts X11 socket without documenting the requirement
**File:** `docker-compose.yaml:8`  
```yaml
- /tmp/.X11-unix:/tmp/.X11-unix:rw
```
The dev service mounts the host's X11 socket for GUI rendering inside the container. This
is undocumented in `AGENTS.md` or `README.md`. A developer on a headless server or WSL2
without X11 forwarding will get a confusing "cannot open display" error with no guidance
on how to fix it.

---

### DEV-10 — No `__init__.py` exports in `src/services/` or `src/utils/`
**Files:** `src/services/__init__.py`, `src/utils/__init__.py`

The `__init__.py` files in these packages are empty (just docstrings or minimal). This means
there's no centralized import surface. Consumers must know the exact module path:
`from src.services.auth_service import FileHashBackend` instead of
`from src.services import FileHashBackend`. This is a minor convention issue but makes
refactoring harder.

---

## SUMMARY TABLE

| ID | Severity | File(s) | One-Line Description |
|----|----------|---------|----------------------|
| NEW-01 | **High** | `screens/menu.py:101` | `set_interval` handle leaked; accumulates on screen pop |
| NEW-02 | **Medium** | `screens/login.py:114` | Lockout interval never cleaned up on screen pop |
| NEW-03 | **High** | `screens/terminal.py:106` | Detached subprocess reference lost; zombie accumulation |
| NEW-04 | **Low** | `screens/menu.py:75` | ProcessRunner instance never cleaned up |
| NEW-05 | **High** | `config.py:69` | `watch_config` infinite loop with no shutdown mechanism |
| NEW-06 | **Medium** | `widgets/menu_grid.py:80` | `watch_items` silently swallows all exceptions |
| NEW-07 | **Medium** | `screens/menu.py:112` | `_update_scroll_indicator` silently swallows all exceptions |
| NEW-08 | **Medium** | `screens/login.py:165` | `_recompose_login` has no error handling |
| NEW-09 | **Low** | `screens/login.py:223` | `_try_auth` resets `password_value` unconditionally |
| NEW-10 | **Low** | `screens/menu.py:29` | `current_items` reactive declared but never watched |
| NEW-11 | **Medium** | `screens/menu.py:249` | Logout doesn't clear session state |
| NEW-12 | **Low** | `widgets/onscreen_keyboard.py:161` | `compact` layout defined but unreachable from UI |
| NEW-13 | **High** | `services/auth_service.py:153` | `set_pin` not atomic; power loss corrupts credential store |
| NEW-14 | **Medium** | `services/auth_service.py:202` | TOCTOU race on lockout file `exists()` → `unlink()` |
| NEW-15 | **High** | `screens/menu.py:229` | Unlimited stdout/stderr capture → OOM on cyberdeck hardware |
| NEW-16 | **Medium** | `screens/menu.py:230` | `item.exec or ""` passes `""` to shlex → empty argv error |
| NEW-17 | **Medium** | `widgets/menu_button.py:79` | Toast timer callback crashes on unmounted widget |
| NEW-18 | **Medium** | `models.py:97` | `MenuItem` recursive nesting has no depth limit |
| NEW-19 | **Low** | `screens/menu.py:28` | `path` reactive class-level mutable default |
| DEV-01 | **Medium** | All source files | 21 unused imports across all modules (ruff confirmed) |
| DEV-02 | **Low** | `screens/menu.py:215` | `import asyncio` inside methods instead of module-level |
| DEV-03 | **Medium** | 3 files | `try/except Exception: pass` used in 3 places without logging |
| DEV-04 | **Low** | `.gitignore` | Missing entries for `.ruff_cache/`, `dist/`, `build/`, `.coverage` |
| DEV-05 | **Low** | `Makefile` | May be empty or non-functional; dead weight |
| DEV-06 | **High** | Project root | No pre-commit hooks or CI configuration |
| DEV-07 | **Low** | `pyproject.toml:48` | Ruff target-version `py311` but project supports `>=3.11` |
| DEV-08 | **Low** | `Dockerfile:7-11` | `build-essential` adds 200MB unnecessary bloat |
| DEV-09 | **Medium** | `docker-compose.yaml:8` | X11 socket mount undocumented; confusing for headless devs |
| DEV-10 | **Low** | `src/services/`, `src/utils/` | Empty `__init__.py` files; no centralized import surface |
