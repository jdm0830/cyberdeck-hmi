# CyberDeckOS — Concurrent Build Waves

## Dependency Graph

```
                    ┌─ AuthService ────┐
                    │  process_runner ─┤
                    │  touch_debounce  │
                    │  keyboard_service│
                    │  utils/          │
                    └─────────────────┘
                              │
                              ▼
       ┌─── config.py ───┬─── theme.py ───┬─── ASCII assets ───┐
       │     (hot-reload) │   (TCSS gen)   │    (data files)    │
       └──────────────────┘                └────────────────────┘
                              │
              ┌───────────────┴──────────────┐
              ▼                              ▼
   ┌─ LoaderScreen ────┐          ┌─ Base Widgets ───┐
   │  LoginScreen      │          │  MenuButton       │
   │  ConfirmScreen    │          │  Toast            │
   │  KeyboardScreen   │          │  ScrollIndicator  │
   │  TerminalScreen   │          │  Breadcrumb       │
   │  MenuScreen       │          │  PinPad           │
   └───────────────────┘          │  MenuGrid         │
              │                   └───────────────────┘
              └──────────────────────┐
                                   ▼
                        ┌─ app.py (screen manager) ─┐
                        │  main.py (CLI + launch)   │
                        └────────────────────────────┘
                                   │
                                   ▼
                        ┌─ tests + systemd + docs ─┐
                        └──────────────────────────┘
```

## Waves

### Wave 0 — Foundation (COMPLETED)
Scaffold: project structure, `main.py` stub, `models.py` scaffold, `Dockerfile`, `docker-compose.yaml`.
**Status**: ✅ Done.

---

### Wave 1 — Backend Services (Run 5 agents in parallel)
**Blocker**: None. These are pure Python modules with no circular or UI dependencies.

| Agent | Task | Files | Success Criteria |
|-------|------|-------|-----------------|
| **W1-A** | **Models Refinement** | `src/models.py` | All Pydantic models pass validation for the full YAML schema (including recursive `MenuItem.items`). Forward refs resolved. Default values match `cyberdeck.yaml.example`. |
| **W1-B** | **AuthService** | `src/services/auth_service.py` | FileHashBackend stores bcrypt hash, validates PIN/password, implements `max_attempts` lockout with JSON state. PAMBackend stub included. Testable with `test_auth.py`. |
| **W1-C** | **ProcessRunner** | `src/services/process_runner.py` | Async subprocess launcher: PTY allocation, pipe mode, env injection, working dir override, stdout capture, signal forwarding. `run(command, terminal=False|True)` API. |
| **W1-D** | **TouchDebouncer** | `src/services/touch_debounce.py` | `Tap`, `LongPress`, and `Swipe` events emitted from raw Textual `MouseDown`/`MouseUp`. 50ms debounce, 800ms long-press, 10px tap jitter tolerance. |
| **W1-E** | **Utils** | `src/utils/paths.py`, `src/utils/validators.py` | XDG path resolution (`~/.config/cyberdeck/`), hex color validation, env var expansion for `exec` paths. |

**Wait for**: All five before Wave 2.

---

### Wave 2 — Config + Theme + Widgets (Run 6 agents in parallel)
**Blocker**: models.py must be stable (Wave 1-A complete).

| Agent | Task | Files | Success Criteria |
|-------|------|-------|-----------------|
| **W2-F** | **Config Loader + Hot Reload** | `src/config.py` | `load_config()` validates full YAML. `watch_config()` polls file mtime and triggers callback. `config_path_resolver()` returns correct tiered search path. |
| **W2-G** | **Theme Engine** | `src/theme.py` | `generate_tcss(theme)` produces Textual-compatible CSS string covering all color vars, border styles, button states, `focus`/`active`/`hover`. Tested against a real Textual App in a standalone script. |
| **W2-H** | **Base Widgets** | `src/widgets/menu_button.py`, `src/widgets/toast.py`, `src/widgets/scroll_indicator.py`, `src/widgets/breadcrumb.py` | `MenuButton` = large tappable button (≥3 cells tall, center-aligned). `Toast` = flash message overlay (auto-dismiss 2s). `ScrollIndicator` = up/down glyphs shown conditionally. `Breadcrumb` = path trail with separator. |
| **W2-I** | **PinPad Widget** | `src/widgets/pin_pad.py` | Numeric 0–9 + backspace grid. Each cell ≥64px equivalent. Displays `•` or `–` per PIN char. Emits `PinEntered` / `PinCleared` / `PinDigit` messages. Touch-friendly. |
| **W2-J** | **ASCII Art Assets** | `assets/ascii_logo.txt`, `assets/defcon_skull.txt` | Two readable 8–12 line ASCII files. `defcon_skull.txt` uses ASCII chars that render well in terminal (block `#` preferred). |
| **W2-K** | **Keyboard Widget** | `src/widgets/onscreen_keyboard.py` | Overlay QWERTY + numeric + symbol layouts. Configurable via YAML `keyboard.layout`. Height ratio 45%. Emits key events. Tap-only. |

**Wait for**: W2-F (config), W2-G (theme), W2-H (base widgets), W2-I (pinpad) before Wave 3.

---

### Wave 3 — Screens (Run 6 agents in parallel)
**Blockers**: theme.py + config.py + base widgets + pinpad + AuthService.

| Agent | Task | Files | Success Criteria |
|-------|------|-------|-----------------|
| **W3-L** | **LoaderScreen** | `src/screens/loader.py` | Displays ASCII art + brand text + duotone progress bar (teal→amber) or spinner. Waits `boot.splash.duration_ms` then auto-pushes `login`. Loads config in background during splash. |
| **W3-M** | **LoginScreen** | `src/screens/login.py` | PIN mode (default): 4-square PIN display + PinPad. Lockout countdown after 3 failures. Optional password mode with OnScreenKeyboard. AES-defcon red pulse for locked state. |
| **W3-N** | **ConfirmScreen** | `src/screens/confirm.py` | Modal yes/no. Two large buttons side-by-side. Default focus on Cancel. Takes `title`, `message`, returns bool. |
| **W3-O** | **TerminalScreen** | `src/screens/terminal.py` | PTY handoff to child process (htop/nmtui). Restores Textual screen state on exit. Handles `Ctrl+C` return. Shows Toast with exit code. |
| **W3-P** | **KeyboardScreen** | `src/screens/keyboard.py` | Overlay version of keyboard for password entry. Floats over LoginScreen. |
| **W3-Q** | **MenuSystem** | `src/screens/menu.py`, `src/widgets/menu_grid.py` | `MenuScreen` renders root or current submenu items via `MenuGrid`. Breadcrumb at top. Back button visible when not at root. Handles `type: "submenu"` navigation and `type: "command"` dispatch. Static navigation works end-to-end: tap → submenu → back. |

**Wait for**: All screens + app.py before Wave 4.

---

### Wave 4 — App Integration (Run 3 agents in sequence)
**Blocker**: ALL screens from Wave 3.

| Agent | Task | Files | Success Criteria |
|-------|------|-------|-----------------|
| **W4-R** | **App + Screen Manager** | `src/app.py` | `CyberDeckApp` registers all screens, manages state machine (Loader → Login → Menu → …). Injects generated TCSS on mount. Validates config and shows Toast on errors. |
| **W4-S** | **Main Entry + CLI** | `src/main.py` | Parses `--config`, `--windowed`, `--debug`. Loads config before app start. Prints friendly error if YAML invalid. Exit code 0 on success. |
| **W4-T** | **Test Suite** | `tests/test_config.py`, `tests/test_auth.py`, `tests/test_menu_navigation.py`, `tests/test_process_runner.py` | All tests pass via `docker compose run --rm dev pytest tests/ -v`. Config tests verify YAML round-trip. Auth tests verify lockout. Navigation tests verify screen transitions. |

---

### Wave 5 — Deployment (Run 1 agent, independent)
**Blocker**: None — can run in parallel with Wave 4.

| Agent | Task | Files | Success Criteria |
|-------|------|-------|-----------------|
| **W5-U** | **Packaging + Docs** | `scripts/install.sh`, `docs/hardware_setup.md`, `cyberdeckos.service` | `install.sh` creates systemd service, enables it, checks deps. `hardware_setup.md` covers Pi + 3.5" SPI TFT + fbterm + gpm. Service file matches plan Section 11.1. |

---

## Estimated Execution

| Wave | Agents | Est. Time | Notes |
|------|--------|-----------|-------|
| 0 | Manual | 30 min | ✅ Done |
| 1 | 5 parallel | 10–15 min | No blockers, all pure Python |
| 2 | 6 parallel | 12–18 min | Needs stable models.py |
| 3 | 6 parallel | 20–30 min | Needs theme + config + widgets |
| 4 | 3 sequential | 15–20 min | Integration + debugging |
| 5 | 1 parallel | 10 min | Docs are easy, can overlap |

**Total estimated build time with parallel agents**: 60–90 minutes  
**Sequential (solo)**: 4–6 hours

---

## Proposed Execution Order

1. **Launch Wave 1** (5 parallel subagents) — right now.
2. After Wave 1 completes, verify `models.py` once, then **launch Wave 2** (6 parallel) + Wave 1-B feedback.
3. After Wave 2 completes, **launch Wave 3** (6 parallel).
4. After Wave 3, **launch Wave 4** (sequential: app.py → main.py → tests).
5. **Wave 5** runs in parallel with Wave 4.

Ready to start Wave 1?
