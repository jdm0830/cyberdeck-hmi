# CyberDeck HMI

A touch-first home screen and pentesting-toolkit launcher for a handheld
cyberdeck. It renders straight to the Linux framebuffer (`/dev/fb0`) on a small
SPI TFT — no desktop, no terminal emulator — so a cheap 320×240 panel boots
directly into a fast, finger-friendly UI with hand-drawn pixel-art icons.

![The home menu](docs/img/home.png)

## What it is

The device is a **pentesting & security tool**: a menu of ~140 command-line
tools (recon, Wi-Fi, sniffing, forensics, radio, …) that you launch and read on
the panel itself. The HMI is the software that makes that usable on a screen the
size of a matchbook:

- **Direct-framebuffer compositor.** A small Pillow/NumPy renderer owns
  `/dev/fb0` and draws regions (fills, text, icons, tiles) with dirty-rect blits
  tuned for a slow SPI bus. No X11, no `fbterm`, no compositor stack.
- **Touch + buttons.** Input comes from the resistive touchscreen and the
  deck's hardware buttons over `evdev`; taps hit-test against the same regions
  the compositor draws, so what you see is what you tap.
- **Drawn icons, not fonts.** Every tool and every screen has a distinct
  procedural glyph — 161 two-tone icons drawn in code (`src/fb/glyphs/`), tinted
  per tool, crisp at 16–28 px.
- **Tools that actually run on the glass.** Capture-style tools stream their
  output into a scrollable, tap-to-copy screen; interactive tools (htop, nmtui,
  editors, games…) run in a built-in PTY terminal (`pyte` VT emulator) framed by
  a consistent Back button.
- **Everything is data.** Screens are YAML (`screens/*.yaml`), the tool
  catalogue is one file per category (`toolkit/*.yaml`), and colours/layout are
  a single source each — so changing the UI rarely means changing Python.

Reference hardware is a Radxa Cubie A7S driving a 320×240 ILI9341 panel, but the
renderer reads its geometry from sysfs and only needs a framebuffer + evdev
input, so it isn't tied to one board.

## Screenshots

| | |
|---|---|
| **Explore** — tool categories | **Recon** — a category's tools |
| ![Explore](docs/img/explore.png) | ![Recon tools](docs/img/category-recon.png) |
| **Tool detail** — command, status, run | **Settings** |
| ![Tool detail](docs/img/tool-detail.png) | ![Settings](docs/img/settings.png) |

_(Rendered through the real compositor with `python -m tools.render_screenshots`.)_

## How it works

```
screens/*.yaml ─┐
toolkit/*.yaml ─┼─▶ loader + models ─▶ paginate ─▶ Compositor ─▶ /dev/fb0
src/fb/glyphs/ ─┘                          ▲                         │
                                     evdev input ◀── touch / buttons ─┘
```

- `src/fb/` — the HMI engine: `framebuffer`/`canvas`/`compositor` (pixels),
  `models`/`loader`/`layout` (YAML screens → resolved regions), `paginate`
  (grids), `input` (evdev), `runtime` (the loop), `terminal` (the PTY VT
  screen), `icons` + `glyphs/` (the drawn icon set), and the service panels
  (`panels`, `settings_panels`, `catalog`, `bluetooth_panel`).
- `toolkit/*.yaml` + `src/tooldata.py` — the tool catalogue as validated data.
- `screens/*.yaml` — the authored screens (home, explore, settings, …).
- `src/` also carries a Textual TUI variant of the same launcher, used for the
  browser emulator during development.

## Try it without the hardware

The HMI itself needs a framebuffer, but you can exercise everything else on any
machine:

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"

.venv/bin/pytest tests/                             # the full suite
.venv/bin/python -m tools.render_screenshots        # render screens → docs/img/
.venv/bin/python -m tools.render_icon_sheet         # the whole icon set → docs/icon-sheet.png
.venv/bin/python -m deploy.fb_preview screens/menu.yaml   # ASCII preview of a screen
make emulator                                       # the Textual variant, in a browser
```

## How to change and extend it

**Add or edit a tool** — open the category file in `toolkit/`, e.g.
`toolkit/recon.yaml`:

```yaml
- id: nmap
  label: nmap (LAN sweep)
  exec: nmap -sn 192.168.1.0/24
  mode: capture          # capture = run & show output; interactive = PTY terminal
  icon: radar-sweep      # a drawer name from src/fb/glyphs/
  icon_color: "#ff6b57"  # optional; defaults to the category hue
  about: Ping-sweep the local /24 for live hosts.
  root: false            # true prefixes sudo
  # example: true        # keep the definition but hide the tile (e.g. not installed)
```

**Add a category** — drop a new `toolkit/<name>.yaml` with an `order:`; it
appears in Explore automatically. No central list to edit.

**Draw a new icon** — add a small two-tone drawer to the right family module in
`src/fb/glyphs/` (over the `_util` helpers) and register it in that module's
`DRAWERS` map, then reference it from a tool's `icon:`. A contract test fails the
build if any icon a tool names has no drawer, so typos can't reach the panel.
Review the whole set with `python -m tools.render_icon_sheet`.

**Edit a screen** — screens are `screens/*.yaml`: regions positioned by rect or
anchor, with `text` / `icon` / `grid` content. All geometry comes from the
tokens in `src/fb/layout.py`; preview with `deploy.fb_preview` before deploying.

Then run `pytest` and `ruff check src/ tests/` — CI runs the same on
Python 3.11–3.13.

## Running it on a device

The HMI runs on a Linux board with a framebuffer panel and evdev input. Deploy
the tree (e.g. to `/opt/cyberdeck-hmi`), build a venv with the project
dependencies, and enable the provided unit so it owns the panel from boot:

```bash
# on the device
python -m src.fb.runtime --screen screens/menu.yaml   # run it directly, or:
sudo cp deploy/fb-hmi.service /etc/systemd/system/ && sudo systemctl enable --now fb-hmi
```

`deploy/fb-hmi.service` unbinds `fbcon`, primes the framebuffer, and restarts on
failure. See `deploy/` for the input daemon and
[`docs/touch-calibration.md`](docs/touch-calibration.md) for the on-device
calibration flow.

## Contributing

Forks and PRs welcome. Keep tools as data (`toolkit/*.yaml`), keep icons in
`src/fb/glyphs/`, and add a test — the suite and `ruff` gate every change. See
[`CONTRIBUTING.md`](CONTRIBUTING.md).

---

# Development & deployment environments

Notes for building and running the project locally.

## Native virtualenv (works everywhere, incl. NixOS)

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest tests/ -v
.venv/bin/ruff check src/ tests/
```

> `.ruff_cache/` / `.pytest_cache/` at the repo root may be root-owned (left by
> past Docker runs). Pass `ruff --cache-dir /tmp/ruff_cache` and expect a
> harmless pytest cache-write warning, or `sudo rm -rf .ruff_cache .pytest_cache`.

## Docker

> **Windowed mode needs X11.** `docker compose run --rm dev` mounts the host X11
> socket and forwards `$DISPLAY`. On a headless host or WSL2 without X11, run the
> **test** service instead (`docker compose run --rm test`) or drop the
> `/tmp/.X11-unix` mount in `docker-compose.yaml`. You may also need
> `xhost +local:` first.

```bash
docker compose build                       # build the dev image once
docker compose run --rm dev                # run windowed (development)
docker compose run --rm dev pytest tests/ -v
docker compose run --rm dev bash           # a shell in the container
```

## Nix shell

```bash
nix-shell shell.nix
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

⚠️ Still needs `pip` inside the Nix shell; the Docker or native-venv workflow is
preferred.

## Development commands

| Command | Purpose |
|---------|---------|
| `docker compose run --rm dev` | Run the app windowed |
| `docker compose run --rm dev pytest tests/ -v` | Run the test suite |
| `docker compose run --rm dev ruff check src/` | Lint |
| `make emulator` | Serve the Textual variant in a browser at the panel's grid |

## Configuration

The UI is data-driven: `screens/*.yaml` and `toolkit/*.yaml` for the framebuffer
HMI, and `cyberdeck.yaml` (copy from `cyberdeck.yaml.example`) for the Textual
variant. `PLAN.md` has the longer-form architecture history.

## License

[MIT](LICENSE).
