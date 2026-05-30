# CyberDeckOS — Architecture & Implementation Plan

## 1. Executive Summary

Build a **fullscreen Textual-based TUI** that takes complete control of the Linux framebuffer/console on a **3.5" resistive touchscreen** cyberdeck. The application provides:

1. A **loader/splash screen** on boot
2. A **login/authentication screen**
3. A **YAML-driven hierarchical menu system** for launching CLI tools, Python scripts, Go/Rust binaries, and any other executable
4. Full tactile-friendly UI accounting for resistive-touch limitations (no multi-touch, lower precision, stylus/finger operation)

**Target Hardware**: 3.5" resistive touchscreen (typical 480×320 or 320×480, either orientation).  
**Target Runtime**: Bare Linux console / framebuffer. No X11/Wayland required. Optional: runs under a minimal window manager if the display uses a DSI/HMI adapter.

---

## 2. Constraints & Design Imperatives

| Constraint | Design Response |
|------------|-----------------|
| **3.5" screen** (~87mm diagonal) | Large text (minimum 14–16px equivalent), no dense tables, maximum 6–8 visible menu items with generous padding |
| **Resistive touch** | Minimum touch-target 48×48 px (ideally 64×64), clear visual hit-states, no reliance on hover, single-finger only |
| **No multi-touch** | All interactions are tap, long-press, or swipe (scroll); no pinch/zoom |
| **Potential stylus use** | Touch targets large enough for finger, but micro-layouts must tolerate stylus precision |
| **Full interface takeover** | Application must be the display manager or an autostart service that owns the TTY/framebuffer; no shell access without authenticating |
| **Embedded / Pi-class CPU** | Python is acceptable, but keep startup < 3s, minimize dependencies, aggressive lazy-loading |

---

## 3. Technology Stack

### 3.1 Primary Framework: Python + Textual

**Rationale**:  
- **Textual** provides a modern reactive widget model, built-in CSS-like theming, screen stack management, and native mouse/touch event support.  
- It can render to any terminal that supports ANSI escape codes, including the Linux framebuffer console via `fbcon` or tools like `fbterm`/`kmscon`.  
- Its `Screen` / `ModalScreen` system maps cleanly to Loader → Login → Menu flows.  
- Large buttons, grids, and scroll views are trivial to build.

**Alternatives considered**:

| Framework | Verdict |
|-----------|---------|
| `textual` | **Chosen** — fastest dev velocity, best touch/mouse support, theming |
| `urwid` | Rejected — older, poorer mouse/click handling, harder theming |
| `rich` (alone) | Rejected — rendering only, no interactive widgets |
| `ratatui` (Rust) | Rejected — excellent performance, but YAML parsing + rapid iteration is slower in Rust for this project scope |
| `bubbletea` (Go) | Rejected — smaller widget ecosystem, Go build toolchain heavier for embedded Pi |
| `Pygame` / `Kivy` | Rejected — these are GUI frameworks requiring X11/fb or OpenGL; add too much complexity for a TUI |

### 3.2 Required Python Dependencies

```text
textual >= 0.85.0
pyyaml >= 6.0
pydantic >= 2.0       # config validation
```

> Note: `python-dotenv` was considered for `.env` loading but **not adopted** —
> nothing in the codebase imports it, so it is intentionally absent from
> `pyproject.toml`. Env injection is handled via the YAML `global.env` /
> per-item `env` maps instead.

### 3.3 System-Level Dependencies

```text
fbterm or kmscon       # if the framebuffer needs a terminal emulator layer
python3-pip
python3-venv
```

---

## 4. YAML Configuration Schema (Specification)

The entire UI structure, behavior, and appearance are driven by a single YAML file (`cyberdeck.yaml`).  
This allows non-programmer customization of menus, colors, icons, and commands.

### 4.1 Top-Level Structure

```yaml
# cyberdeck.yaml — CyberDeck TUI Configuration

meta:
  name: "CyberDeckOS"
  version: "1.0.0"
  author: "User"

boot:
  splash:
    enabled: true
    duration_ms: 2000           # minimum display time
    logo_text: "CyberDeckOS"
    logo_subtext: "v1.0.0"
    spinner: true               # show progress spinner
    show_boot_log: false        # optional: show last N kernel/boot messages

login:
  enabled: true
  method: "pin"                # "pin" | "password" | "none"
  max_attempts: 3
  lockout_duration_seconds: 30
  pin_length: 4                # for method: pin
  allow_password_fallback: true
  background: "default"        # or "stars" | "matrix" | custom ascii art path
  session_timeout_seconds: 0    # 0 = no timeout

display:
  resolution:
    width: 480
    height: 320
  orientation: "landscape"     # "landscape" | "portrait"
  font_scale: 1.2              # multiplier for base font
  touch_feedback: true         # flash button on press
  haptic_feedback: false       # future: GPIO haptic
  show_scrollbars: false       # on-screen scroll indicators only when scrollable
  auto_hide_cursor: true

theme:
  # Duotone Dark (Ghostty-inspired palette)
  # Multi-tone scheme: purple primary text | teal active | amber highlights | red errors
  primary: "#00d4aa"           # teal/cyan — active states, active navigation, structural color
  secondary: "#ffb800"        # warm amber/gold — highlights, warnings, emphasis
  background: "#1a1924"        # deep charcoal with purple undertone (very dark)
  surface: "#232130"          # slightly elevated surfaces for cards/buttons
  error: "#ff3366"             # bright red-pink — errors, failures, critical
  success: "#00ff88"           # mint green — confirms, OK, running
  text: "#cfc9e8"             # light lavender/purple — primary body text
  muted: "#6c6782"            # purpled grey — disabled, metadata, secondary text
  border: "#2e2c3d"           # deep purple slate — borders and dividers
  accent_warm: "#ffb800"     # warm accent (amber/gold)
  accent_cool: "#00d4aa"      # cool accent (teal/cyan)
  defcon_red: "#ff4444"      # bold red — DEFCON accents, lockout, danger states
  defcon_glow: "#ffb800"     # amber glow — DEFCON active element halo
  font:
    default: "ibm-plex-mono"   # textual builtin name or custom CSS font-family
    size_header: 18
    size_body: 14
    size_small: 12
  border_style: "round"          # "round" | "solid" | "none"
  button:
    padding: [1, 2]            # [vertical, horizontal] in "cell" units
    min_height: 3
  ascii_art: true              # enable ASCII art branding on loader and screens
  ascii_art_font: "block"      # "block" | "slant" | "small" — selected for readability at small sizes
  defcon_mode: true            # DEFCON-inspired visual motifs (see ascii_art examples below)

global:
  env:
    PYTHONUNBUFFERED: "1"
    MY_CUSTOM_VAR: "hello"
  working_directory: "/home/deck/projects"
  on_launch:
    flash_message: true
    show_terminal: false       # if true, embed a terminal widget (experimental)
    confirm_exit: true         # confirm before returning to menu from launched app

keyboard:
  enabled: true                # on-screen keyboard for login / optional dialogs
  layout: "qwerty"             # "qwerty" | "numeric" | "compact"
  float: true                  # overlay rather than push content
  height_ratio: 0.45            # 45% of screen height when active

menu:
  style: "grid"                # "grid" | "list" | "sidebar"
  columns: 2                   # for grid: adapt to portrait/landscape
  show_icons: true
  show_back_button: true
  back_label: "< Back"
  breadcrumb: true             # show category path at top

  items:
    - id: "network"
      label: "Network"
      icon: "globe"            # textual icon or emoji/ascii shorthand
      color: "#4488ff"
      type: "submenu"
      items:
        - id: "wifi"
          label: "WiFi Manager"
          type: "command"
          exec: "sudo nmtui"
          terminal: true         # launch in embedded or external terminal
        - id: "bluetooth"
          label: "Bluetooth"
          type: "command"
          exec: "bluetoothctl"
          terminal: true

    - id: "tools"
      label: "Tools"
      icon: "hammer"
      type: "submenu"
      items:
        - id: "htop"
          label: "System Monitor"
          type: "command"
          exec: "htop"
          terminal: true
        - id: "python_script_demo"
          label: "Python Demo"
          type: "command"
          exec: "/usr/bin/python3 /home/deck/scripts/demo.py"
          working_directory: "/home/deck/scripts"
          env:
            DEMO_MODE: "1"
          confirm: false
        - id: "rust_app"
          label: "Rust App"
          type: "command"
          exec: "/home/deck/bin/my_rust_tool"
        - id: "go_app"
          label: "Go Service"
          type: "command"
          exec: "/home/deck/bin/my_go_daemon"
          background: true        # run detached; show a "running" indicator

    - id: "settings"
      label: "Settings"
      icon: "cog"
      type: "submenu"
      items:
        - id: "reboot"
          label: "Reboot"
          type: "command"
          exec: "sudo reboot"
          confirm: true
          confirm_message: "Reboot the system?"
        - id: "poweroff"
          label: "Power Off"
          type: "command"
          exec: "sudo poweroff"
          confirm: true
          confirm_message: "Shut down?"
        - id: "refresh_ui"
          label: "Reload Config"
          type: "internal"
          action: "reload_config"
```

### 4.2 YAML Schema Validation Rules (Pydantic)

| Rule | Behavior on Violation |
|------|----------------------|
| Every `id` must be unique across the entire menu tree | Log error, skip duplicate |
| `exec` path must exist (if absolute) or resolve in `$PATH` | Show warning badge on menu item, allow attempt anyway |
| `confirm_message` required when `confirm: true` | Use default `"Are you sure?"` |
| Circular submenu references | Reject at load time |
| `color` must be valid hex/CSS color | Fall back to theme primary |

---

## 5. Application Architecture

### 5.1 Module Layout

```
cyberdeck-tui/
├── cyberdeck.yaml                  # user configuration (not in source tree; lives at /etc/cyberdeck/ or ~)
├── pyproject.toml / requirements.txt
├── README.md
├── AGENTS.md
├── docs/
│   └── hardware_setup.md
├── src/
│   ├── __init__.py
│   ├── main.py                     # entry point: App instance, CLI args, logging setup
│   ├── config.py                   # YAML loader + Pydantic models + hot-reload watcher
│   ├── app.py                      # Textual App subclass; screen manager; global CSS
│   ├── theme.py                    # runtime theme builder from YAML → Textual CSS
│   ├── models.py                   # shared dataclasses: MenuItem, Command, BootConfig, etc.
│   ├── screens/
│   │   ├── __init__.py
│   │   ├── loader.py               # SplashScreen: spinner, boot log, timed transition
│   │   ├── login.py                # LoginScreen: PIN/password entry, attempts, lockout
│   │   ├── menu.py                 # MenuScreen: dynamic grid/list of MenuItems
│   │   ├── terminal.py             # TerminalScreen: runs application inside textual Terminal widget or external
│   │   ├── confirm.py              # ConfirmScreen: reusable yes/no modal
│   │   ├── keyboard.py             # OnScreenKeyboard overlay/widget
│   │   └── settings.py             # optional runtime settings editor (Phase 2)
│   ├── widgets/
│   │   ├── __init__.py
│   │   ├── menu_button.py          # Large tappable button; touch-friendly sizing
│   │   ├── menu_grid.py            # Responsive grid container for menu items
│   │   ├── breadcrumb.py           # Path trail: Tools > Network > WiFi
│   │   ├── pin_pad.py              # Numeric PIN entry widget (4 squares)
│   │   ├── toast.py                # flash message overlay
│   │   └── scroll_indicator.py     # subtle up/down arrows when content overflows
│   ├── services/
│   │   ├── __init__.py
│   │   ├── process_runner.py       # asyncio subprocess launcher; stdout/stderr drain; return codes
│   │   ├── auth_service.py         # PIN/Password verification (pluggable: sqlite, file hash, PAM)
│   │   ├── touch_debounce.py       # Input filter: reject spurious double-taps, apply long-press
│   │   └── keyboard_service.py     # Manages on-screen keyboard state, layouts, focus
│   ├── styles/
│   │   └── base.tcss               # base Textual CSS; theme.py injects vars at runtime
│   └── utils/
│       ├── __init__.py
│       ├── paths.py                # resolve XDG dirs, fallback config paths
│       └── validators.py           # path existence, color parsing, env expansion
├── tests/
│   ├── test_config.py
│   ├── test_auth.py
│   ├── test_menu_navigation.py
│   └── test_process_runner.py
└── scripts/
    ├── install.sh                  # systemd service install, deps check
    └── theme_preview.py          # standalone script to preview themes on dev machine
```

### 5.2 State Machine

```
[ Linux Boot ]  →  [ TTY / fbterm initialized ]  →  [ cyberdeck-tui exec ]
         │
         ▼
   ┌─────────────┐
   │   LOADER    │  ◄──── SplashScreen (min 2s, plus async init)
   └──────┬──────┘
          │
          ▼
   ┌─────────────┐
   │    LOGIN    │  ◄──── LoginScreen (PIN/password); max attempts; lockout
   └──────┬──────┘
          │ authenticated
          ▼
   ┌─────────────┐
   │    MENU     │  ◄──── MenuScreen (root items; navigate into submenus)
   └──────┬──────┘        │
          │                │ tap item → command
          │                ▼
          │         ┌──────────────┐
          │         │   CONFIRM    │  (if confirm: true)
          │         └──────┬───────┘
          │                │
          │                ▼
          │         ┌──────────────┐
          │         │  TERMINAL /  │  (if terminal: true → embedded; else external capture)
          │         │  RUNNER      │
          │         └──────┬───────┘
          │                │ exit
          │                ▼
          │         ┌──────────────┐
          └────────►│    MENU      │  (return with toast: "Exited with code 0")
                    └──────────────┘
```

The TUI **never** drops to a shell. If the application crashes, a watchdog systemd unit restarts it.

---

## 6. Screen Designs (3.5" Touch-Optimized)

### 6.1 Loader Screen (`loader.py`) — DEFCON / ASCII Art Theme

**Branding concept**: A DEFCON-inspired ASCII skull rendered in block ASCII, using the full palette: purple text, teal outline, warm amber glow, red accents for the eyes/DEFCON motif. On the tiny 3.5" screen, a compact 8–12 line ASCII mark is readable and visually striking.

Example placeholder (custom art file at `assets/ascii_logo.txt`):

```
    .-""""""-.     
   /          \       CyberDeckOS
  |   OO  OO   |      v1.0.0
  |     __     |      DEFCON Edition
   \  (____)  /
    '-.____.-'
         ▼ skull motif — teal outline, amber glow, red eyes
```

Screen layout:

```
┌─────────────────────────────────────┐
│                                     │
│         .-""""""-.                  │   ← ASCII art from asset file
│        /          \                 │     (DEFCON-inspired or custom)
│       |   OO  OO   |                │
│       |     __     |                │
│        \  (____)  /                 │
│         '-.____.-'                  │
│                                     │
│      CyberDeckOS  v1.0.0          │
│      ━━━━━━━━○───────              │   ← duotone progress (teal→amber)
│                                     │
│         Initializing...             │
│                                     │
└─────────────────────────────────────┘
```

- **Minimum display time**: 1500–3000 ms so the user sees branding even on fast boots.
- **ASCII art**: Load from `assets/ascii_logo.txt` or `assets/defcon_skull.txt`. Fallback to block-rendered text if file is missing.
- **Loading indicator**: A duotone progress bar that shifts from teal (left) to amber (right), or a chaser spinner in the secondary color.
- **Background tasks**: load config, validate YAML, warm theme cache.
- If `show_boot_log: true`, replace logo area with a scrollable log pane on lower half, keeping a small header brand.

### 6.2 Login Screen (`login.py`)

**PIN Mode (recommended for resistive touch)**:

```
┌─────────────────────────────────────┐
│  [========  LOCKED  ========]       │   ← header with lock icon
│                                     │
│        Enter PIN                    │
│                                     │
│        [•] [•] [ ] [ ]              │   ← 4 boxes, fill on entry
│                                     │
│ ┌────┐ ┌────┐ ┌────┐                │
│ │ 1  │ │ 2  │ │ 3  │                │
│ └────┘ └────┘ └────┘                │
│ ┌────┐ ┌────┐ ┌────┐                │   ← large numeric pad,
│ │ 4  │ │ 5  │ │ 6  │                  │   minimum 64×64 px cells
│ └────┘ └────┘ └────┘                │
│ ┌────┐ ┌────┐ ┌────┐                │
│ │ 7  │ │ 8  │ │ 9  │                │
│ └────┘ └────┘ └────┘                │
│       ┌────┐ ┌────┐                │
│       │ 0  │ │ ⌫  │                │
│       └────┘ └────┘                │
└─────────────────────────────────────┘
```

- After 3 failed attempts: show lockout countdown overlay.
- Touching a digit emits a brief highlight flash.
- **No keyboard dependency** — all interaction is tap-only. Optional hardware GPIO keypad can map to the same PIN service.

**Password Mode**:
- Shows an on-screen QWERTY keyboard overlay (compact, 2-row + shift/symbols).
- Use `keyboard.height_ratio: 0.45` so the password field stays visible above.
- Show `••••` as typed.

### 6.3 Menu Screen (`menu.py`)

**Grid Mode (landscape 480×320)**:

```
┌─────────────────────────────────────┐
│  ≡ CyberDeckOS    Network   >     │   ← breadcrumb + home icon
├─────────────────────────────────────┤
│┌────────────┐ ┌────────────┐      │
││  📡        │ │  🛠️         │      │
││  Network   │ │  Tools     │      │   ←touch cells: 224×~96
││            │ │            │      │
│└────────────┘ └────────────┘      │
│┌────────────┐ ┌────────────┐      │
││  ⚙️        │ │  📂         │      │
││  Settings  │ │  Files     │      │
││            │ │            │      │
│└────────────┘ └────────────┘      │
│┌────────────┐                      │
││  🚪        │                      │
││  Log Out   │                      │
│└────────────┘                      │
│            [ ↑ scroll ↑ ]          │   ← subtle if more content
└─────────────────────────────────────┘
```

**List Mode (portrait or preference)**:
- Full-width rows, icon + label + chevron for submenus.
- Each row min-height 3 text lines (~48–64 px).

**Interaction Model**:
| Gesture | Action |
|---------|--------|
| **Tap** | Activate item (command or submenu) |
| **Long-press (800ms)** | Show context info/description tooltip |
| **Swipe up/down** | Scroll page if items overflow |
| **Swipe left** | Navigate back (equivalent to Back button) |

### 6.4 Confirm Modal (`confirm.py`)

```
┌─────────────────────────────────────┐
│                                     │
│    ┌───────────────────────────┐    │
│    │  Run "Reboot"?            │    │
│    │                           │    │
│    │  Shut down the system?    │    │
│    │                           │    │
│    │  [  Cancel  ] [   OK   ] │    │   ← large side-by-side buttons
│    └───────────────────────────┘    │
│                                     │
└─────────────────────────────────────┘
```

- Always dangerous commands (reboot, poweroff, destructive scripts) require confirmation.
- Focus defaults to **Cancel** to prevent accidental destructive actions.

### 6.5 Terminal Screen (`terminal.py`)

Two strategies, chosen per-command in YAML:

1. **`terminal: true` + `embedded: true`** (if the tool is curses/TUI and we want seamless feel):  
   Launch using Textual's built-in `Terminal` widget (experimental but functional for ncurses apps) or hand off to `fbterm` in a subwindow.

2. **`terminal: true` + `embedded: false`** (safer default):  
   Switch to a raw PTY screen that runs the process fullscreen, then return to menu on `Ctrl+C` or process exit. This is the recommended mode for `htop`, `nmtui`, `vim`, etc.

3. **`terminal: false`**:  
   Run process via `asyncio.create_subprocess_exec`, capture stdout/stderr.  
   Show a "Running…" spinner overlay. On completion, show a toast with exit code and last lines of output.

---

## 7. Touch Input Handling (`touch_debounce.py`)

Resistive touchscreens generate noisy coordinates and bounce on press/release. We add a software filter layer:

```python
class TouchDebouncer:
    DEBOUNCE_MS = 50          # ignore changes within 50ms
    LONG_PRESS_MS = 800       # long-press threshold
    TAP_MAX_MOVE_PX = 10      # max movement to still count as a tap
    MIN_TARGET_PX = 48        # enforced by UI layout, not filter
```

Algorithm:
1. Record `(x, y, t)` on `MouseDown`.
2. On `MouseUp` within `DEBOUNCE_MS` + movement < `TAP_MAX_MOVE_PX` → emit **Tap**.
3. If held > `LONG_PRESS_MS` with movement < `TAP_MAX_MOVE_PX` → emit **LongPress**.
4. Filter out duplicate down/up pairs within `DEBOUNCE_MS`.
5. Convert swipe (large delta, short time) to directional scroll events or Back navigation.

Textual already processes mouse events from Linux gpm or the terminal's mouse reporting.  
If the framebuffer terminal does **not** report mouse (e.g., bare `fbcon`), integrate `gpm` or read tslib events directly as an optional backend.

---

## 8. Process Runner Service (`process_runner.py`)

```python
class ProcessRunner:
    """
    Launches a command with:
      - optional PTY allocation for TUI apps (htop, vim)
      - env var injection from YAML + global env
      - working_directory override
      - stdout/stderr capture for non-terminal commands
      - signal forwarding (SIGTERM on app shutdown)
      - automatic cleanup on unexpected exit
    """
```

Key behaviors:

| Flag | Behavior |
|------|----------|
| `terminal: true` | Allocate pseudo-terminal; app receives direct terminal control. When process exits, return to menu. |
| `terminal: false` | Run in background pipe mode; show status overlay. |
| `background: true` | Detach process; add to a "Running Jobs" tray. Allow user to kill later. |
| `confirm: true` | Show ConfirmScreen before executing. |

All processes are launched under the same UID as the TUI (avoids setuid complexity). If `sudo` is needed, configure `sudoers` NOPASSWD for the specific commands.

---

## 9. Authentication Service (`auth_service.py`)

Pluggable backends via an abstract base class:

```python
class AuthBackend(ABC):
    async def authenticate(self, credential: str) -> bool: ...
    async def is_locked_out(self) -> tuple[bool, int]: ...  # (locked, seconds_remaining)
    async def record_failure(self): ...
    async def record_success(self): ...
```

**Backends**:
1. **FileHashBackend** (default): Store bcrypt hash of PIN/password in `~/.config/cyberdeck/auth.hash`.  
   Generate on first boot if missing.
2. **PAMBackend**: Delegate to Linux PAM (allows any system user login). Better for multi-user decks.
3. **NoneBackend**: Skip login entirely (`login.enabled: false`).

Lockout: After `max_attempts`, increment a timestamp in a small JSON status file. Reject further attempts until `lockout_duration_seconds` has elapsed.

---

## 10. Theme Engine (`theme.py`)

At startup, `theme.py` consumes the YAML `theme:` stanza and generates a runtime `.tcss` stylesheet:

```css
/* generated.tcss — injected into Textual App */
Screen { background: $background; }
MenuButton {
    background: $surface;
    color: $text;
    border: solid $border;
    height: auto;
    min-height: 3;
    content-align: center middle;
    padding: 1 2;
}
MenuButton:focus { background: $primary; color: $background; }
MenuButton:active { background: $secondary; }
```

- Support for ** swapping themes at runtime** (if a menu item reloads config).
- `font_scale` multiplies `size_header`, `size_body`, `size_small` during generation.

---

## 11. Linux Interface Takeover Strategy

### 11.1 Boot-to-TUI Flow

1. **Bootloader** (`u-boot` or GRUB) → Linux kernel
2. **Init system** (`systemd` recommended) starts `multi-user.target`
3. **TTY allocation**:
   - Disable `getty` on `tty1` so there is no login shell competing for the framebuffer.
   - Create a systemd service `cyberdeck-tui.service`:

```ini
[Unit]
Description=CyberDeckOS
After=systemd-user-sessions.service

[Service]
Type=simple
User=deck              # your user; or root if TUI needs sudo-less hardware
Environment="TERM=linux"
Environment="TERMINFO=/usr/share/terminfo"
ExecStartPre=/usr/bin/chvt 1
ExecStart=/home/deck/.local/bin/cyberdeck-tui --config /etc/cyberdeck/cyberdeck.yaml
Restart=always
RestartSec=2
StandardInput=tty
StandardOutput=tty
TTYPath=/dev/tty1
TTYReset=yes
TTYVHangup=yes
TTYVTDisallocate=yes

[Install]
WantedBy=graphical.target
```

4. **Framebuffer Terminal**:
   - On pure framebuffer (no GPU/X11), `fbterm` or `kmscon` provides a faster terminal with proper font rendering.
   - Alternatively, use `conspy` concepts or the built-in Linux console (`fbcon`). Ensure the console font is large enough (`setfont` with a large PSF).

5. **Input Stack**:
   - Enable `gpm` if using a PS/2 or USB mouse/touchscreen kernel driver that produces `/dev/input/mouse0` events.
   - With many Pi TFT screens, the driver already injects into the input layer; `gpm` translates those to terminal mouse sequences.
   - For tslib-capable resistive screens, consider a small `tslib` → `gpm` bridge or read `/dev/input/event*` directly if `gpm` is unavailable.

6. **No Window Manager**:
   - The TUI owns the console. No X11, no Wayland, no `matchbox-window-manager`, no `weston`.
   - This minimizes RAM/CPU footprint and eliminates compositing latency.

### 11.2 Preventing Escape to Shell

- Disable `Ctrl+Alt+Fn` VT switching (or mask them in `systemd-logind`).
- Configure the kernel console to ignore `Magic SysRq` dangerous keys, or mask `SysRq` entirely (`kernel.sysrq = 0`).
- The TUI captures `Ctrl+C` when `terminal: true` (it passes through to the child process). If the TUI itself receives `SIGINT`, trap and show a Settings → Shutdown confirmation rather than crashing.
- Remove `bash` as the user's shell; set it to `/usr/local/bin/cyberdeck-tui` or a wrapper that execs the TUI. (Alternative: keep bash but auto-start the TUI in `.bash_profile`.)

---

## 12. Implementation Phases

### Phase 0 — Project Scaffold (Week 1, Day 1) ✅ COMPLETED
- [x] Create directory structure, `pyproject.toml`, `.gitignore`
- [x] Pin Textual version, add Pydantic + PyYAML
- [x] Write `README.md` with quickstart for dev machine (no TFT required)
- [x] Write base `main.py` that launches a blank Textual app in fullscreen
- [x] Create `AGENTS.md` with project-specific agent instructions
- [x] Create example `cyberdeck.yaml.example` file
- [x] Scaffold all module files (`config.py`, `models.py`, `theme.py`, `app.py`, services, screens, widgets)

### Phase 1 — Configuration & Theming (Week 1, Days 2–3) ✅ COMPLETED
- [x] Implement `models.py` with Pydantic schema matching Section 4 (W1-A) ✅
- [x] Implement `config.py`: YAML loader, validation, hot-reload watcher (asyncio + os.stat) ✅
- [x] Implement `theme.py`: complete TCSS generation from ThemeConfig ✅
- [x] Create tests for all Wave 1 modules (69 tests passing)

### Phase 2 — Core Screens (Week 1, Days 4–7) [IN PROGRESS]
- [ ] `LoaderScreen`: splash, timed delay, progress spinner
- [ ] `LoginScreen` with PIN pad (`PinPad` widget)
- [x] `AuthService` with `FileHashBackend` (W1-B) ✅
- [ ] `MenuScreen` with `MenuGrid` / `MenuButton` widgets
- [ ] Static navigation: root → submenu → back, all from a sample `cyberdeck.yaml`
- [ ] `ConfirmScreen` modal
- [ ] Unit tests for navigation and auth

### Phase 3 — Process Execution (Week 2, Days 1–3)
- [x] `ProcessRunner`: async subprocess with PTY and pipe modes (W1-C) ✅
- [ ] `TerminalScreen`: handoff-and-return behavior for `htop`-style apps
- [ ] `Toast` widget for flash messages
- [ ] Test launching real dummy scripts (Python, bash)

### Phase 4 — Touch & Input Polish (Week 2, Days 4–5)
- [ ] `TouchDebouncer`: integrate into Textual mouse events at App level
- [ ] Tune `MIN_TARGET_PX`, swipe detection, long-press
- [ ] On-screen keyboard widget (`KeyboardScreen` / overlay)
- [ ] Add `keyboard:` YAML section, wire to Login and optional text fields

### Phase 5 — Embedded / Deployment (Week 2, Days 6–7)
- [ ] `scripts/install.sh`: systemd service, dependency check, font install
- [ ] Document framebuffer setup (`fbterm`, `gpm`, `kmscon` alternatives)
- [ ] Create hardware setup guide (`docs/hardware_setup.md`) for 3.5" Pi TFT (Waveshare, etc.)
- [ ] Integration test: deploy to real Pi/cyberdeck, validate touch targets under finger
- [ ] Package a default `assets/ascii_logo.txt` and `assets/defcon_skull.txt` for out-of-the-box branding

### Phase 6 — Advanced Features (Future)
- [ ] Background jobs tray (show/kill detached processes)
- [ ] Settings editor GUI (change PIN, theme, brightness if GPIO backlight)
- [ ] Plugin system: user Python modules that render custom widgets inside the TUI
- [ ] Screensaver / display blanking after idle timeout (GPIO backlight control)
- [ ] GPIO button support (hardware navigation buttons as fallback)
- [ ] DEFCON badge integration: auto-detect DEF CON WiFi (DC/NOC) and switch to a "con mode" skin with badge-readable status

---

## 13. Risks & Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Textual does not handle resistive touchscreen mouse events | **High** | Test immediately on target hardware. Fallback: write a tiny `evdev` reader that injects synthesized textual mouse events. |
| 3.5" screen too small for readable 2-column grid | **Medium** | Default to portrait single-column `list` mode. Make `display.orientation` adaptive. |
| ProcessRunner hangs on interactive child that does not exit | **Medium** | Implement timeout watchdog per process; allow force-kill from UI. |
| Embedded terminal breaks Textual screen state | **Medium** | Use external PTY swap rather than embedding ncurses inside Textual. Restore terminal state on return. |
| User locks themselves out (forgot PIN) | **Low** | Provide a hardware button combo or serial console recovery that bypasses auth once. |
| Boot time > 10s to TUI | **Medium** | Delay non-essential imports (lazy-load YAML validation only after splash shows). Use PyInstaller or Nuitka for AOT compile if Python startup is too slow. |

---

## 14. Success Metrics

- [ ] Cold boot to interactive Login screen in < 10 seconds on Raspberry Pi 4 / CM4.
- [ ] YAML config change reflects without code edits within 1 second of reload trigger.
- [ ] Every touch target is ≥ 48 px; ≥ 64 px for critical actions (Back, Cancel, numeric keys).
- [ ] All menu navigation is completable with taps only (no physical keyboard required).
- [ ] No shell access without authentication when configured.
- [ ] 100% test coverage on `config`, `auth`, and `process_runner` modules.

---

## 15. Appendices

### A. Sample `cyberdeck.yaml` (Minimal)

```yaml
meta:
  name: "CyberDeckOS"

boot:
  splash:
    enabled: true
    duration_ms: 1500

login:
  enabled: true
  method: "pin"
  pin_length: 4

display:
  orientation: "landscape"

menu:
  style: "grid"
  columns: 2
  items:
    - id: "top"
      label: "System Monitor"
      type: "command"
      exec: "htop"
      terminal: true
    - id: "off"
      label: "Power Off"
      type: "command"
      exec: "sudo poweroff"
      confirm: true
```

### B. Recommended Hardware Config (Raspberry Pi + 3.5" Waveshare TFT)

1. Enable SPI and install display overlay in `/boot/config.txt`:
   ```
   dtoverlay=waveshare35a:rotate=270
   ```
2. Install `fbcp` (framebuffer copy) if using a secondary SPI display that mirrors HDMI.
3. Set console font large: `setfont /usr/share/consolefonts/Uni3-TerminusBold32x16.psf.gz`
4. Install `gpm` for mouse translation: `sudo apt install gpm`
5. Optional: `fbterm` for TrueColor and larger font range: `fbterm -s 24`

### C. Development Mode (No TFT)

Run locally in any terminal for rapid iteration:

```bash
python -m src.main --config ./dev_config.yaml --windowed
```

The `--windowed` flag prevents fullscreen takeover and logs events to stdout.

### D. ASCII Art Asset Management

CyberDeckOS supports per-theme ASCII art in `assets/`:

```
assets/
├── ascii_logo.txt          # default brand mark
├── defcon_skull.txt        # DEFCON-inspired skull/crossbones
├── defcon_badge.txt        # DEF CON badge silhouette
└── custom/                 # user-provided art
    └── my_logo.txt
```

`theme.ascii_art_font` selects line-art rendering style:
- `block` — thick `#` characters (crisp on small screens)
- `slant` — leaning characters (requires more horizontal space)
- `small` — compact, minimal width for portrait orientation

At runtime the art is read once, wrapped in a Rich `Panel` with the primary accent color border. On the loader screen it is vertically centered with the version string beneath. On login it can appear as a small header watermark.

### E. DEFCON Motif Guidelines

When `theme.defcon_mode: true`:
- Borders and active elements shift to a warm amber glow; red for lockout/danger states.
- Accent icons use hacker-culture symbolic references (lock, skull, terminal, antenna, shield).
- Login lockout countdown uses a bold red-pink pulse.
- The root menu can include a special "Night Mode" toggle that flips primary/secondary duotone colors for low-light DEFCON village use.

---

*End of Plan*
