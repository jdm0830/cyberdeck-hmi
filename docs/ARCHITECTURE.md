# CyberDeckOS Architecture

## System Overview

CyberDeckOS is a Python + Textual TUI that takes over the Linux console/framebuffer on small embedded screens (3.5" resistive touch). It provides a YAML-driven menu launcher with authentication, process execution, and custom theming.

## Module Map

```
src/
├── __init__.py
├── main.py              # Entry point: argparse, logging, App.run()
├── app.py               # CyberDeckApp: Screen manager, theme injection, event wiring
├── config.py            # YAML loader + validation + hot-reload watcher
├── models.py            # Pydantic models: Config, Theme, MenuItem, Auth, etc.
├── theme.py             # TCSS generator from ThemeConfig → Textual CSS
├── screens/
│   ├── loader.py         # SplashScreen: ASCII art, progress, timed transition
│   ├── login.py          # PIN/password entry, lockout, authentication
│   ├── menu.py           # Root/submenu rendering, navigation
│   ├── confirm.py        # Yes/no modal for destructive commands
│   ├── terminal.py       # PTY handoff for ncurses/TUI child processes
│   └── keyboard.py       # On-screen keyboard overlay
├── widgets/
│   ├── menu_button.py    # Large tappable button (≥3 cells)
│   ├── menu_grid.py      # Responsive 2-column grid layout
│   ├── pin_pad.py        # Numeric 0–9 + backspace entry grid
│   ├── toast.py          # Auto-dismiss flash message overlay
│   ├── breadcrumb.py     # Category path trail
│   └── scroll_indicator.py # Up/down arrows when content overflows
├── services/
│   ├── process_runner.py  # Async subprocess: PTY, capture, detach
│   ├── auth_service.py    # FileHashBackend / PAMBackend + lockout
│   ├── touch_debounce.py  # Raw touch → tap/long-press/swipe gestures
│   └── keyboard_service.py # Keyboard layout manager and focus
└── utils/
    ├── paths.py           # XDG dirs, exec resolution
    └── validators.py      # Hex colour, resolution, env expansion
```

## Screen Lifecycle

```
[ Boot ]
   ↓
LoaderScreen   ──minimum_splash_duration──┐
   (loads config, builds theme)          │
   ↓                                      │
LoginScreen    ──authenticated?──┬──yes──┘
   (PIN/password entry)           │
   ↓                              no → back
MenuScreen     ──navigate──→ SubMenuScreen
   │                        (recurse)
   └── command ──confirm?──┬──yes──→ ConfirmScreen
                             │            │
                             │            ↓
                             │      TerminalScreen (PTY)
                             │      or ProcessRunner (capture)
                             │            │
                             └──────────────┘
                                    return → MenuScreen
```

## Data Flow

### Configuration → Runtime

1. `config.py::load_config()` reads `cyberdeck.yaml` → Pydantic `Config` object
2. `theme.py::generate_tcss()` turns `Config.theme` → CSS string
3. `app.py` mounts the CSS string on the App at runtime
4. `config.py::watch_config()` polls mtime; reload re-parses YAML and re-injects CSS

### Touch → Gesture → Action

1. Textual emits `MouseDown` / `MouseUp`
2. `TouchDebouncer.on_mouse_down/up()` classifies into `Gesture`
3. Screens consume `Gesture` via message handlers:
   - `tap` → activate focused widget
   - `long_press` → show item description
   - `swipe_left` → navigate back
   - `swipe_up/down` → scroll content

### Menu → Command → Execution

1. `MenuScreen` renders `MenuItem` list from `Config.menu.items`
2. On tap, `MenuScreen` dispatches:
   - `type: "submenu"` → push new MenuScreen with nested items
   - `type: "command"` → call `ProcessRunner.run()`
   - `type: "internal"` → call app method (e.g., `reload_config`)
3. `ProcessRunner` allocates PTY or pipe based on `terminal:` flag
4. On process exit, Toast shows exit code → pop back to MenuScreen

## Authentication Flow

```
PIN entered → AuthBackend.authenticate(credential)
   │
   ├─ FileHashBackend ──┬─ new install → default PIN "0000" + store hash
   │                    │- existing  → read hash → compare bcrypt
   │                    └─ failure → record_failure() → lockout?
   │
   └─ PAMBackend      → Linux PAM (future)

Lockout State:
   JSON at ~/.config/cyberdeck/auth.lockout
   {"attempts": 3, "timestamp": "2026-06-01T23:00:00Z"}
```

## Theme System

The theme is **not** a static CSS file. At runtime:

1. `ThemeConfig` dict is loaded from YAML
2. `generate_tcss()` interpolates color values directly into a CSS string
3. `app.stylesheet.parse()` applies it to the running App
4. Changing theme at runtime re-generates the CSS and updates the stylesheet

This allows dynamic "Night Mode" or "DEFCON Mode" switches without restart.

## Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| Textual (not urwid/ratatui) | Best widget model + mouse/touch + built-in CSS theming |
| Pydantic for config | Type-safe YAML, auto-validation, good errors |
| Async ProcessRunner | Non-blocking UI during command execution |
| PTY stepping-stone | Full PTY allocation is hard; Popen pipes work for now |
| File-based auth | No database dependency on embedded hardware |
| JSON lockout state | Human-readable, easy to debug, easy to delete for recovery |

## Future Architecture

- **Plugin system**: User Python modules loaded from `~/.config/cyberdeck/plugins/`
- **GPIO button fallback**: Hardware nav buttons map to Textual key events
- **Screensaver**: Idle timeout blanks screen via GPIO backlight control
- **DEFCON WiFi detection**: Auto-switch theme when connected to DC/NOC SSID
