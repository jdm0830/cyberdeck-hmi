# API Reference

## Entry Points

### `src.main::main()`

Parses `--config`, `--windowed`, `--debug` CLI arguments and launches `CyberDeckApp`.

```python
def main() -> int:
    ...
```

Returns `0` on normal exit.

---

## Configuration

### `src.models::Config`

Root Pydantic model. All sub-models have sensible defaults.

```python
Config(
    meta={"name": "CyberDeckOS"},
    boot=BootConfig(...),
    login=AuthConfig(...),
    display=DisplayConfig(...),
    theme=ThemeConfig(...),
    keyboard=KeyboardConfig(...),
    menu=MenuConfig(...),
)
```

### `src.config::load_config(path: str | Path) -> Config`

Load and validate a YAML file. Raises `FileNotFoundError` or `ValidationError`.

### `src.config::config_path_resolver() -> Path`

Resolve config path in order:
1. `CYBERDECK_CONFIG` env var
2. `~/.config/cyberdeck/cyberdeck.yaml`
3. `/etc/cyberdeck/cyberdeck.yaml`

---

## Services

### `AuthBackend`

Abstract base class for authentication.

| Method | Returns | Description |
|--------|---------|-------------|
| `authenticate(credential: str)` | `bool` | Verify PIN/password |
| `is_locked_out()` | `tuple[bool, int]` | `(locked, seconds_remaining)` |
| `record_failure()` | `None` | Increment failure counter |
| `record_success()` | `None` | Reset failure counter |

### `FileHashBackend`

Default implementation. Stores bcrypt hash in `~/.config/cyberdeck/auth.hash`.

```python
backend = FileHashBackend(max_attempts=3, lockout_duration_seconds=30)
backend.set_pin("1234")
assert backend.authenticate("1234") is True
```

### `ProcessRunner`

Async process launcher.

| Method | Description |
|--------|-------------|
| `run(command, terminal=False, capture_output=True)` | Run and await completion, return `ProcessResult` |
| `run_detached(command)` | Launch without awaiting, return `subprocess.Popen` |
| `terminate(pid)` | SIGTERM → wait 2s → SIGKILL |

### `ProcessResult`

Dataclass with fields: `returncode`, `stdout`, `stderr`, `command`, `duration_ms`.

### `TouchDebouncer`

Gesture classifier.

```python
debouncer = TouchDebouncer()
debouncer.on_mouse_down(x, y, button, timestamp_ms)
gesture = debouncer.on_mouse_up(x, y, button, timestamp_ms)
# Gesture.type in {"tap", "long_press", "swipe_left", "swipe_right", "swipe_up", "swipe_down"}
```

---

## Utilities

### `src.utils.paths`

| Function | Returns | Description |
|----------|---------|-------------|
| `get_config_dir()` | `Path` | `~/.config/cyberdeck/` (creates dirs) |
| `get_data_dir()` | `Path` | `~/.local/share/cyberdeck/` (creates dirs) |
| `get_assets_dir(config_path=None)` | `Path` | Config parent or default data dir |
| `resolve_exec_path(command)` | `Path \| None` | Absolute path or PATH search |

### `src.utils.validators`

| Function | Returns | Description |
|----------|---------|-------------|
| `is_valid_hex_color(color)` | `bool` | Validates `#RGB` or `#RRGGBB` |
| `expand_env_vars(value)` | `str` | Replace `$VAR` and `${VAR}` |
| `parse_resolution(res)` | `tuple[int, int]` | Parse `"480x320"` → `(480, 320)` |

---

## Theme

### `src.theme::generate_tcss(theme: ThemeConfig) -> str`

Produces a Textual CSS string from a `ThemeConfig` instance. Covers:
- `Screen`, `Static`, `Label`, `RichLog`
- `Button` (default, hover, focus, `-error`)
- Utility classes: `.breadcrumb`, `.brand`, `.version`, `.ascii-art`
