# deck_emulator — 2.8" SPI TFT browser window

Runs the **live** CyberDeckOS TUI in a browser, framed as the horizontal 2.8"
SPI panel (ILI9341, 320×240, resistive touch + microSD). What you click in the
browser is the real app — same code that runs on the deck — so it's a shared
window both a developer and a reviewer can watch without flashing hardware.

> A live capture (`docs/screenshots/emulator.png`) is produced by
> `python deck_emulator/run.py --measure`-style headless runs; PNGs under
> `docs/screenshots/` are gitignored (SVGs are the tracked source), so generate
> it locally rather than expecting it in the tree.

## Run

```bash
make emulator            # → http://127.0.0.1:8000, opens a browser
make emulator-login      # boot to the PIN pad instead of straight to the menu
```

or directly, for more control:

```bash
python deck_emulator/run.py --port 8000        # serve
python deck_emulator/run.py --config my.yaml   # serve a specific config
python deck_emulator/run.py --measure          # headless: print the xterm grid
```

Needs the `dev` extra (`pip install -e ".[dev]"`), which pulls in
[`textual-serve`](https://github.com/Textualize/textual-serve). The emulator
writes an ephemeral `HOME`/config under `/tmp`, so it never touches your real
prefs.

## How it works

`textual-serve` runs `cyberdeckos --windowed` behind a websocket and streams it
to xterm.js in the browser. We hand it a custom template
(`templates/app_index.html`) that:

- draws the device shell — gold SPI pin header, microSD slot, touch ripple;
- **pins the xterm grid to 53×20**, what fbterm renders on a 320×240 panel with
  a 6×12 console font. The app flexes its own layout to that grid, exactly as it
  does on the deck.

### Retuning the grid

The grid is a product of the glass-box size and the font size, both in
`:root` in the template (`--tft-fs`, `--tft-cell-h`, `--tft-cols/--tft-rows`).
After changing them, confirm the negotiated grid:

```bash
python deck_emulator/run.py --measure     # → "negotiated grid: 53x20 cols x rows"
```

`--measure` boots the server, loads it in headless Chrome, and reads the
cols/rows xterm negotiated over the websocket (surfaced via `document.title` by
a small probe in the template).

## Relationship to the real panel

This emulates the **render + touch** surface, not the plumbing. On-device the
stack is `fbterm` + `cyberdeck_touchd.py` (touch→SGR mouse); see `deploy/`. The
emulator is for iterating on layout/flow at the panel's true character grid.
