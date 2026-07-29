# fb HMI — unified input architecture (RP2040 → A7S → HMI)

How every physical control on the deck reaches the fb HMI, why QMK doesn't fit
this board, and where each responsibility lives. Companion to `fb-hmi.md` /
`fb-hmi-terminal.md`. Hardware routing is authoritative in the **`a7s-cyberdeck`**
repo (`backplane/SCHEMATIC.md`, `input/`); this doc is the software contract.

## The controls (backplane `SCHEMATIC.md` §6)

RP2040-Zero (A1), **inputs only**, analog joystick:

- 8 buttons: on-shield **BTN1–4** (GP2–5), off-board **BTN5/6** (GP6/7),
  **JOY_SW** (GP8, joystick click), **ENC_SW** (GP11, encoder click)
- **Encoder** rotation: ENC_A/ENC_B (GP12/GP13)
- **Joystick**: analog thumbstick, **JOY_X/JOY_Y** on ADC GP26/27

## The one fact that drives everything: it's UART, not USB

The RP2040↔A7S link is **UART2** (`GP0 TX → A7S PB1`, `GP1 RX ← A7S PB0`, 115200
8N1), *not* USB. Consequences:

- **QMK does not apply.** QMK's value — HID keystrokes, layers, VIA remap —
  assumes the controller is a USB-HID device to the host. Over UART there is no
  HID. The controller is a **serial event reporter**; all keyboard/mouse
  semantics happen on the A7S.
- **The RP2040 can't be reflashed from the A7S** over this link (see
  *Firmware flashing* below). So firmware must stay simple and stable, and
  **all remapping lives on the host** (config, no reflash).

## Layered architecture

```
RP2040 (CircuitPython)          A7S daemon (deck-input-daemon.py)      fb HMI (src/fb)
────────────────────────        ─────────────────────────────────     ──────────────────
raw GPIO/ADC  ──UART2──►  serial events ──map (input-map.json)──►  uinput ──evdev──► intents
"B3:D" "E:+" "J:412,690"        keyboard keycodes + a mouse           Key/Nav/Scroll/
                                (joystick → REL motion)               Select/Back/Soft/Pointer
```

**Division of labour**

1. **RP2040 firmware = dumb reporter.** Emits raw physical events; assigns *no*
   meaning. Reflashed only to change *what physical events exist* (rare).
2. **A7S daemon = the "QMK equivalent."** Maps serial events → standard **uinput**
   devices via a config file: a **keyboard** (the 8 buttons + encoder detents →
   keycodes) and a **mouse** (joystick → relative motion + a click button).
   Remap = edit the map + reload the daemon (hot-reload, no reflash).
3. **fb HMI input library (`src/fb/input.py`) = intents.** Reads ordinary evdev
   (touch + keyboard + mouse) and emits semantic events the screens consume.
   Because the daemon presents standard devices, any third-party app on the
   platform gets a normal keyboard + mouse too.

## Serial protocol (v2 — extend the current `Bn:D/U`)

Current firmware only emits `B1..B4 :D/:U`. Target, still one ASCII line per
event, `\n`-terminated, 115200 8N1:

| Line | Meaning |
|---|---|
| `Bn:D` / `Bn:U` | button *n* (1–8) down / up |
| `E:+` / `E:-` | encoder one detent CW / CCW |
| `J:x,y` | joystick raw ADC (0–1023 each), sent while off-centre, rate-limited (~20–50 ms), plus one centred sample on return |
| `HB` | heartbeat (ignored) |

**Keep the joystick raw/analog on the wire.** Reporting `J:x,y` (not a
pre-thresholded dpad) is what lets the host offer *both* directional-nav and
pointer from one stream. If the firmware collapsed it to 4 directions, pointer
mode would be impossible.

## A7S daemon: serial → standard uinput

- **Buttons + encoder → a uinput keyboard.** Config maps each of the 8 buttons
  and the two encoder detents to a keycode. Default binding (all remappable):
  A=Select, B=Back, BTN1–4 = the four context soft-keys, ENC_SW/JOY_SW spare,
  encoder → wheel/`KEY_*`.
- **Joystick → a uinput mouse.** Integrate `J:x,y` (centre = 512,512; deadzone)
  into `REL_X`/`REL_Y` with a response curve. Always a mouse on the wire; the
  *nav-vs-pointer* decision is made host-side by the active screen (below).
- The map is the existing `input-map.json` concept (`cyberdeck_input`), so a
  Settings screen can edit bindings and the daemon hot-reloads — **no reflash to
  remap.**

## fb HMI: intents, and joystick modes

`src/fb/input.py` grows from "touch + 4 buttons" into a reader over **touch +
keyboard + mouse** that emits intents:

- `Key(text, ctrl, alt, keysym)` — real keyboard **and** the RP2040 keyboard are
  interchangeable → terminal PTY / text entry.
- `Select` / `Back` — A / B (whatever the map assigns).
- `Soft(index 0–3)` — the four context buttons → the HMI's bottom-bar actions
  (hardware buttons and on-screen buttons become the same thing).
- `Scroll(delta)` — encoder.
- Joystick, **mode chosen by the active screen**:
  - **nav** (HMI + terminal default): threshold mouse motion → `Nav(dir, repeat)`
    for fast directional movement through lists / long text / scrollback. *Not a
    pointer.*
  - **pointer** (third-party apps opt in): pass `Pointer(dx, dy)` + `Click`.

Terminal consumption: `Key`→PTY stdin · `Nav`/`Scroll`→scrollback (`pyte
HistoryScreen`) · `Back`→exit · `Soft`→per-screen actions · `Select`→jump-to-live.

## Firmware flashing: the SBC cannot reflash the RP2040 (as wired)

Three independent blockers (`backplane/SCHEMATIC.md`, `BRINGUP-V2.md`):

1. **No UART bootloader** — the RP2040 boot ROM flashes only over **USB**
   (UF2/PICOBOOT); a UART link can't invoke it.
2. **SWD is not routed to the A7S** (only the Flipper's internal SWD exists, NC).
3. **The RP2040 USB isn't connected to the A7S** and is unsafe to use while
   mated — its 5V/VBUS **back-drives the +5V rail (no diode)**. *Reprogram only
   unpowered/unmated, from a laptop.*

So today, reflashing = unmate, plug the RP2040 into a **laptop**, BOOTSEL, copy
UF2. Because the firmware is a dumb reporter, this is **rare** (only to add a
physical event); day-to-day remapping is host-side config.

**To enable SBC-driven reflash later, pick one:**

- **SWD tap + OpenOCD (recommended).** Wire the RP2040-Zero's SWDIO/SWCLK pads to
  two spare A7S GPIO (SPARE0–2 = PG3/4/5 on breakout J7). OpenOCD (`linuxgpiod`
  bitbang, `rp2040` target) flashes over SWD from the deck — no USB, no BOOTSEL,
  no back-power, **unbrickable**. ~2 wires; fits the "spare GPIO reserved for
  future I/O" note.
- **UART self-flash bootloader (no rewire, riskier).** A second-stage updater in
  firmware receives an image over UART2 and self-flashes. No hardware change, but
  custom, slow at 115200, and a bad update **bricks the UART path** → laptop
  recovery.

## Build order

1. **Host intent library** (`src/fb/input.py`): consume touch+keyboard+mouse →
   `Key/Nav/Scroll/Select/Back/Soft/Pointer`; joystick mode per screen. Deck-
   independent, unit-testable with synthetic evdev events. Lands the terminal's
   `Key→PTY` path for any keyboard immediately.
2. **Extend the daemon + `Bn` protocol** to all 8 buttons + encoder + joystick
   (add the mouse uinput device); wire the `input-map.json` bindings.
3. **RP2040 firmware v2**: report the full control set (`code_deck.py`).
4. *(optional, later)* SWD tap for SBC-side reflash.

Steps 1 (this repo) and 2–3 (`a7s-cyberdeck`) are independent until integration.
