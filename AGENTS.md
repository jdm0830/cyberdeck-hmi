# Agent Instructions: CyberDeckOS

## Project Context

CyberDeckOS is a Python + Textual TUI that takes over the Linux console/framebuffer on cyberdeck hardware with a 3.5" resistive touchscreen. It provides a YAML-configured menu launcher with loader, login, and menu screens.

## Build Environment

The host is **NixOS**. Docker is the most reproducible workflow, but a **native
virtualenv works too** — the Nix-provided Python bundles a working `pip`:

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest tests/ -v
.venv/bin/ruff check src/ tests/ --cache-dir /tmp/ruff_cache   # root may own ./.ruff_cache
```

**Docker workflow**:
```bash
docker compose build              # once
docker compose run --rm dev       # run the app (needs X11; see README)
docker compose run --rm test      # run tests (headless)
```

CI (`.github/workflows/ci.yml`) runs ruff + pytest on Python 3.11–3.13.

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
