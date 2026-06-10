# Running CyberDeckOS on the deck (ILI9486 SPI panel)

The deck (Radxa Cubie A5E, Debian 11 arm64) shows a **480×320 ILI9486 SPI panel**
as a bare framebuffer console on `tty1` — no X/Wayland. Getting the Textual TUI
on it (with touch) takes two pieces:

1. **fbterm** — a framebuffer terminal emulator. The raw Linux VT console does
   **not** implement the alternate-screen / cursor / mouse escapes Textual uses,
   so pointing the app at `/dev/tty1` yields a blank screen + blinking cursor.
   fbterm draws to `/dev/fb0` and gives the app a real pty. (`kmscon` is KMS-only
   and will NOT drive an fbdev/SPI panel.)
2. **`cyberdeck_touchd.py`** — a touch→mouse pty bridge. fbterm has no usable
   pointer input, so the bridge owns the app's pty: fbterm renders + feeds the
   keyboard, the bridge reads the **ADS7846** resistive touchscreen
   (`/dev/input/event4`) and injects **SGR(1006) mouse** events.
   **tap = click, vertical swipe = wheel-scroll** (Textual only scrolls on wheel).

## One-time deck setup

```sh
apt install -y git fbterm python3-evdev      # python3-evdev = bridge dep
# Python 3.11+ via uv (distro python is 3.9; the app needs >=3.11):
curl -LsSf https://astral.sh/uv/install.sh | sh
~/.local/bin/uv python install 3.12
cd /opt/cyberdeck-tui
~/.local/bin/uv venv --python 3.12 .venv
~/.local/bin/uv pip install --python .venv/bin/python -e .
install -Dm644 cyberdeck.yaml.example /etc/cyberdeck/cyberdeck.yaml   # if absent
```

Code is deployed from the dev box with `git archive HEAD | ssh root@DECK 'tar -x -C /opt/cyberdeck-tui'`
(the deck has no Gitea deploy key — it's a one-way push). See the `deck-deploy` memory.

## Calibrate touch (once)

Tap the four corners in order — **TL, TR, BR, BL**, one firm tap each. The
prompts print to *this* (SSH) side; the panel is blank during calibration.

```sh
systemctl stop cyberdeck-tui.service 2>/dev/null   # free the touchscreen
python3 /opt/cyberdeck-tui/deploy/cyberdeck_touchd.py --calibrate \
  --cal /etc/cyberdeck/touch-cal.json
```

Writes `/etc/cyberdeck/touch-cal.json`. Hand-tunable keys: `natural_scroll`
(flip if scroll feels backwards), `scroll_cells` (finger travel per wheel notch),
`tap_cells` (travel before a tap counts as a swipe), plus `swap_xy/invert_x/
invert_y/x_min/x_max/y_min/y_max`. Only one process may read `event4` at a time —
kill any stray `--calibrate` before launching.

## Run it

One launcher figures out the rest. `cyberdeck-launch.py` inspects the
framebuffer + input devices and execs the right stack — no need to pick a
command per device:

| What it detects | Mode | What it runs |
| --- | --- | --- |
| small fbdev (≤800px wide) + a touchscreen | `panel` | fbterm + `cyberdeck_touchd.py` (touch→SGR mouse), `TEXTUAL_ANIMATIONS=none` |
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

Not yet tried (needs the device): raise the fbtft **SPI clock / fps** in the
panel's device-tree overlay (`spi-max-frequency`, `fps`), and tune the fbterm
font size (`-s N`) so the cell grid matches the app's ~60-column design.
