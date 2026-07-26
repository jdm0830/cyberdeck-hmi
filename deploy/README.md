# Running CyberDeckOS on the deck (v2 backplane, ILI9341 SPI panel)

The deck is the **A733 (A7S) v2 backplane** (Armbian trixie, aarch64). It shows a
**320×240 ILI9341 SPI panel** (`fb_ili9341`) as a bare framebuffer console on
`tty1` — no X/Wayland. Getting the Textual TUI on it (with touch) takes two
pieces:

1. **fbterm** — a framebuffer terminal emulator. The raw Linux VT console does
   **not** implement the alternate-screen / cursor / mouse escapes Textual uses,
   so pointing the app at `/dev/tty1` yields a blank screen + blinking cursor.
   fbterm draws to `/dev/fb0` and gives the app a real pty. It is a **256-color**
   terminal (not truecolor), so the launcher hands the app `TERM=xterm-256color`
   — otherwise the inherited `TERM=linux` clamps Textual to 16 flat colors.
2. **`cyberdeck_touchd.py`** — a touch→mouse pty bridge. fbterm has no usable
   pointer input, so the bridge owns the app's pty: fbterm renders + feeds the
   keyboard, the bridge reads the **ADS7846** resistive touchscreen and injects
   **SGR(1006) mouse** events. **tap = click, vertical swipe = wheel-scroll**
   (Textual only scrolls on wheel). Front buttons are handled separately by
   `deck-input.service` (UART→uinput), which arrives as normal keys through the VT.

## One-time deck setup

System Python is **3.13** (≥3.11), so no `uv`/standalone-CPython dance — a plain
venv works. `apt-get update` **first**: the trixie index goes stale fast and a
pinned `.deb` will 404. trixie also strips `ensurepip`, so `venv` needs the
**versioned** `python3.13-venv` package (not plain `python3-venv`).

```sh
apt-get update
apt-get install -y fbterm python3-evdev fonts-terminus python3.13-venv
cd /opt/cyberdeck-tui
python3 -m venv .venv
.venv/bin/pip install -e .                                   # textual 8.x, pydantic 2.x
install -Dm644 cyberdeck.yaml.example /etc/cyberdeck/cyberdeck.yaml   # if absent
```

Mask `brltty` — it auto-runs on this image and registers a phantom keyboard
input device (pure downside on the deck):

```sh
systemctl mask --now brltty.service brltty.socket
```

Code is deployed from the dev box (the deck has no Gitea deploy key — one-way push):

```sh
git archive HEAD | ssh root@192.168.220.151 'tar -x -C /opt/cyberdeck-tui'
```

## Calibrate touch (once)

The device-tree overlay already applies `ti,swap-xy` + min/max, so the ADS7846
evdev emits screen-oriented coords. The touch bridge has its **own** calibration
layer on top (raw ADC → terminal cells); its ILI9486-era defaults
(`swap_xy=true, invert_y=true`) double-transform this panel and scramble taps.
Fix by capturing this panel's real corners — the tool self-derives orientation
and range, so it cancels out whatever the DT already did:

```sh
systemctl stop cyberdeck-tui.service            # free the touchscreen (one reader only)
python3 /opt/cyberdeck-tui/deploy/cyberdeck_touchd.py --calibrate \
  --cal /etc/cyberdeck/touch-cal.json
systemctl start cyberdeck-tui.service
```

Tap the four corners in order — **TL, TR, BR, BL**, one firm tap each. Prompts
print to *this* (SSH) side; the panel is blank during calibration. Writes
`/etc/cyberdeck/touch-cal.json` (device-local, not in the repo, survives reboot).
Hand-tunable keys: `natural_scroll` (flip if scroll feels backwards),
`scroll_cells` (finger travel per wheel notch), `tap_cells` (travel before a tap
counts as a swipe), plus `swap_xy/invert_x/invert_y/x_min/x_max/y_min/y_max`.

## Run it

One launcher figures out the rest. `cyberdeck-launch.py` inspects the
framebuffer + input devices and execs the right stack — no need to pick a
command per device:

| What it detects | Mode | What it runs |
| --- | --- | --- |
| small fbdev (≤800px wide) + a touchscreen | `panel` | fbterm + `cyberdeck_touchd.py` (touch→SGR mouse), `TERM=xterm-256color`, `TEXTUAL_ANIMATIONS=none` |
| a relative pointer (e.g. the Crowview Note trackpad) | `desktop` | `cyberdeck_moused.py` (trackpad→SGR mouse + a visible cursor) — no fbterm |
| neither | `bare` | the app straight (dev shells / SSH) |

The app flexes its own layout to the terminal size, so the launcher only picks
the input/render plumbing. Force a mode with `--mode panel|desktop|bare`, point
at a different binary with `--app`, or preview the decision with `--dry-run`.

Live/transient (gone on reboot):

```sh
systemctl stop getty@tty1.service
systemd-run --unit=cyberdeck-tui --collect \
  -p StandardInput=tty -p StandardOutput=tty -p TTYPath=/dev/tty1 -p TTYReset=yes \
  /usr/bin/python3 /opt/cyberdeck-tui/deploy/cyberdeck-launch.py
```

Persistent (boots straight into the TUI):

```sh
install -m644 deploy/cyberdeck-tui.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now cyberdeck-tui.service     # Conflicts= stops getty@tty1
```

Restore the plain login console anytime:
`systemctl stop cyberdeck-tui && systemctl start getty@tty1`.

On a normal display (HDMI/Crowview Note) you can also just run it from a shell —
the launcher picks `desktop` mode automatically:

```sh
python3 /opt/cyberdeck-tui/deploy/cyberdeck-launch.py
```

## SPI panel is slow — what's been done and what's left

Every framebuffer flush is drawn line-by-line over SPI, so **repaint frequency**
matters more than anything. In-repo mitigations: the status bar repaints only
when its text changes (idle ≈ 1 repaint/min, not /sec), the loader animates at
4fps not 10, `TEXTUAL_ANIMATIONS=none`, fbterm cursor-blink off, and the PIN pad
is compact so it fits ~20 rows without clipping/scrolling.

Not yet tuned (needs the device): the fbtft **SPI clock / fps** in the panel's
device-tree overlay (`spi-max-frequency`, `fps`), and the fbterm font size
(`-s N`) so the cell grid matches the app's layout at 320×240.

## Colour on the panel — fbterm is the bottleneck (temporary)

The **panel itself does full RGB565 colour** — proven by `deploy/fbtest.py`, which
writes raw colour bars straight to `/dev/fb0` (bypassing fbterm) and shows vivid,
correct red/green/blue/etc. But **fbterm mangles colour**: through it, this panel
only renders the **8 base ANSI colours in bold** (`ESC[1;32m` = true green). Its
256-colour cube shows teal/grey, truecolor shows grey, and the 90-97 "bright"
codes and non-bold ANSI show grey. `deploy/colortest.sh` is the on-glass probe
that established this (run it under fbterm on tty1).

Consequences baked into the current theme (interim, until the renderer below):

- Launcher sets **`TERM=xterm`** (16-colour), not `xterm-256color`.
- The **`Matrix Green`** palette is all ANSI-green (`#00aa00`), and every text rule
  carries **`text-style: bold`** — bold is *mandatory* for colour to show.
- Bar/segment colours are emitted as **literal theme hex + bold in `theme.py`**
  (not `$`-vars, which can fall back to Textual's grey defaults).
- Menu/status icons use **font-safe BMP glyphs**, not emoji — the DejaVu/Terminus
  panel fonts have no emoji, so emoji render as `?`. Verify a glyph before using
  it: `fc-list ":charset=<HEX>" family`.

**Direction:** replace fbterm with a **direct-`/dev/fb0` renderer** (Pillow →
RGB565, dirty-region updates) that pixel-renders the Textual UI — full colour +
true colour emoji, and the foundation for a graphical HMI. SDL2/pygame are out
(they need KMS/DRM; this is a bare fbtft fbdev). `fbtest.py` proves the pipeline.

The real panel grid is **45×17** (DejaVu at fbterm `font-size=12`), not 53×20 —
size screens to that.
