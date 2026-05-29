# Agent Instructions: CyberDeckOS

## Project Context

CyberDeckOS is a Python + Textual TUI that takes over the Linux console/framebuffer on cyberdeck hardware with a 3.5" resistive touchscreen. It provides a YAML-configured menu launcher with loader, login, and menu screens.

## CRITICAL: Build Environment

**Always use Docker for building and testing.** The host is **NixOS** and lacks standard Python tooling (no native `venv`, `pytest`, or `pip` behavior). Do not attempt to run `python -m venv` or `pytest` directly on the host — it will fail.

**Development workflow**:
```bash
docker compose build              # once
docker compose run --rm dev       # run the app
docker compose run --rm dev pytest tests/ -v   # run tests
```

## Key Design Decisions

1. **Framework**: Textual (not urwid/ratatui/bubbletea) — best widget model + mouse/touch support
2. **Color Theme**: Duotone Dark (Ghostty-inspired) — purple primary text (`#cfc9e8`), teal active (`#00d4aa`), amber/gold highlights (`#ffb800`), red errors (`#ff4444`)
3. **Touch**: All targets ≥ 64px, debounced input, swipe navigation, no hover reliance
4. **Screens**: Loader → Login → Menu → (Confirm) → Terminal/Runner → back to Menu
5. **Config**: Single YAML file drives the entire UI; hot-reloadable

## Structure

- `src/main.py` — entry point, CLI args
- `src/app.py` — Textual App subclass, screen manager
- `src/config.py` — YAML loader + Pydantic validation
- `src/theme.py` — runtime CSS generation from YAML theme
- `src/screens/` — Loader, Login, Menu, Terminal, Confirm, Keyboard
- `src/widgets/` — MenuButton, MenuGrid, PinPad, Toast, ScrollIndicator
- `src/services/` — ProcessRunner, AuthService, TouchDebouncer, KeyboardService

## Development Notes

- Run via Docker: `docker compose run --rm dev`
- `--windowed` flag for dev mode (prevents fullscreen takeover)
- No `pip install` or `pytest` directly on NixOS host
- The TUI must be completable with taps only (no physical keyboard required)
- All process launching is async via `asyncio.create_subprocess_exec`
- Touch debounce is critical for resistive screens (50ms filter, 800ms long-press)

## Testing

```bash
docker compose run --rm dev pytest tests/ -v
```

## Deploying to Hardware

See `docs/hardware_setup.md` for systemd service, framebuffer terminal, gpm mouse, and SPI display setup.
