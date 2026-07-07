#!/usr/bin/env python3
"""Touch → SGR-mouse pty bridge for the CyberDeckOS TUI under fbterm.

On the deck the TUI runs inside ``fbterm`` (which draws to the ILI9486 SPI
framebuffer and feeds the keyboard). fbterm has no usable pointer input for a
resistive panel, so this bridge supplies it:

    fbterm ── renders + keyboard ──▶ this bridge ──owns the pty──▶ cyberdeckos
                                       ▲
                          /dev/input/eventN (ADS7846 resistive touch)

The bridge spawns the child app on a pty it controls, shuttles bytes both ways
(keyboard in, app output out), and converts touch events into **SGR (1006)
mouse** escape sequences written into the app's pty — so Textual sees a tap as a
click and a finger-drag as a button-drag (list scroll).

Raw ADC (0..4095 per axis) is mapped to terminal cells via a calibration file
(swap/invert/min/max), since a resistive panel's axes are often rotated and its
usable range is well inside 0..4095. Generate one with ``--calibrate``.

Usage:
    cyberdeck_touchd.py [--touch DEV] [--cal FILE] -- <command> [args...]
    cyberdeck_touchd.py --calibrate [--touch DEV] [--cal FILE]

Runs on the deck's system python3 (needs python3-evdev). The child app is
whatever command you pass (e.g. the venv's ``cyberdeckos``).
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import pty
import select
import signal
import struct
import sys
import termios
import time
import tty

from evdev import InputDevice, ecodes, list_devices

DEFAULT_CAL = "/etc/cyberdeck/touch-cal.json"
# Sane starting guess for a Waveshare 3.5" (ADS7846); --calibrate overwrites it.
DEFAULT_CAL_DATA = {
    "swap_xy": True,  # ADS7846 is commonly rotated 90° vs the ILI9486 panel
    "invert_x": False,
    "invert_y": True,
    "x_min": 200,
    "x_max": 3900,
    "y_min": 200,
    "y_max": 3900,
    # Gesture tuning (not part of corner calibration; safe to hand-edit).
    "natural_scroll": True,  # drag down → content follows down (reveals above)
    "tap_cells": 2,  # vertical travel (cells) before a tap becomes a swipe
    "scroll_cells": 2,  # cells of finger travel per one wheel notch
    "long_press_ms": 500,  # press-and-hold (no drag) this long → right-click
}


def find_touch(explicit: str | None) -> InputDevice:
    if explicit:
        return InputDevice(explicit)
    for path in sorted(list_devices()):
        try:
            dev = InputDevice(path)
        except OSError:
            continue
        abs_codes = dict(dev.capabilities().get(ecodes.EV_ABS, []))
        is_ts = ecodes.ABS_X in abs_codes and (
            "ADS7846" in dev.name or "Touchscreen" in dev.name or "touch" in dev.name.lower()
        )
        if is_ts:
            return dev
        dev.close()
    raise SystemExit("cyberdeck-touchd: no touchscreen found (try --touch /dev/input/eventN)")


def load_cal(path: str) -> dict:
    try:
        with open(path) as fh:
            data = json.load(fh)
        return {**DEFAULT_CAL_DATA, **data}
    except (OSError, ValueError):
        return dict(DEFAULT_CAL_DATA)


def raw_to_cell(rx: int, ry: int, cal: dict, cols: int, rows: int) -> tuple[int, int]:
    """Map a raw ADC sample to a 1-based (col, row) terminal cell."""
    if cal["swap_xy"]:
        rx, ry = ry, rx
    xspan = max(1, cal["x_max"] - cal["x_min"])
    yspan = max(1, cal["y_max"] - cal["y_min"])
    nx = (rx - cal["x_min"]) / xspan
    ny = (ry - cal["y_min"]) / yspan
    nx = min(1.0, max(0.0, nx))
    ny = min(1.0, max(0.0, ny))
    if cal["invert_x"]:
        nx = 1.0 - nx
    if cal["invert_y"]:
        ny = 1.0 - ny
    col = 1 + int(round(nx * (cols - 1)))
    row = 1 + int(round(ny * (rows - 1)))
    return col, row


def win_size(fd: int) -> tuple[int, int]:
    try:
        packed = fcntl.ioctl(fd, termios.TIOCGWINSZ, b"\0" * 8)
        rows, cols, _, _ = struct.unpack("HHHH", packed)
        if rows and cols:
            return rows, cols
    except OSError:
        pass
    return 40, 60  # ILI9486 480x320 fallback


# ── SGR(1006) mouse encoders ──────────────────────────────────────────────────
def sgr_press(col: int, row: int) -> bytes:
    return f"\x1b[<0;{col};{row}M".encode()


def sgr_release(col: int, row: int) -> bytes:
    return f"\x1b[<0;{col};{row}m".encode()


def sgr_wheel(up: bool, col: int, row: int) -> bytes:
    btn = 64 if up else 65  # SGR wheel-up / wheel-down
    return f"\x1b[<{btn};{col};{row}M".encode()


def sgr_rpress(col: int, row: int) -> bytes:
    return f"\x1b[<2;{col};{row}M".encode()  # button 2 → Textual right-click


def sgr_rrelease(col: int, row: int) -> bytes:
    return f"\x1b[<2;{col};{row}m".encode()


def run_bridge(touch: InputDevice, cal_path: str, cmd: list[str]) -> int:
    cal = load_cal(cal_path)
    rows, cols = win_size(1)

    pid, master = pty.fork()
    if pid == 0:  # child: stdin/out/err are the pty slave + controlling tty
        os.execvp(cmd[0], cmd)
        os._exit(127)

    # Parent owns the master end + the real fbterm tty (fds 0/1/2).
    fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    old = termios.tcgetattr(0)
    tty.setraw(0)  # pass keystrokes + app output through untouched (no OPOST/ICANON)

    def on_winch(_sig, _frm):
        nonlocal rows, cols
        rows, cols = win_size(0)
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    signal.signal(signal.SIGWINCH, on_winch)

    # gesture state: tap = click, vertical swipe = wheel-scroll. We deliberately
    # emit NO continuous motion events (those flood Textual with repaints and are
    # the source of the lag on a slow SPI panel).
    pressed = False
    rx = ry = 0
    down_cell: tuple[int, int] | None = None  # where the finger landed
    anchor_row = 0  # last row a wheel notch was emitted at
    is_swipe = False  # has this gesture become a scroll?
    down_at = 0.0  # monotonic time the finger landed
    long_fired = False  # has this press already emitted a right-click?
    natural = bool(cal.get("natural_scroll", True))
    tap_cells = max(1, int(cal.get("tap_cells", 2)))
    scroll_cells = max(1, int(cal.get("scroll_cells", 2)))
    long_press_s = max(0.05, int(cal.get("long_press_ms", 500)) / 1000.0)

    def emit(seq: bytes) -> None:
        os.write(master, seq)

    try:
        while True:
            # While a finger rests (not yet a swipe or long-press), wake up at the
            # long-press deadline even with no new input, so a still hold fires.
            timeout = None
            if pressed and down_cell is not None and not is_swipe and not long_fired:
                timeout = max(0.0, long_press_s - (time.monotonic() - down_at))
            r, _, _ = select.select([0, master, touch.fd], [], [], timeout)
            # Deadline reached with the finger still down and unmoved → right-click.
            if (
                not r
                and pressed
                and down_cell is not None
                and not is_swipe
                and not long_fired
                and time.monotonic() - down_at >= long_press_s
            ):
                emit(sgr_rpress(*down_cell))
                emit(sgr_rrelease(*down_cell))
                long_fired = True
            if 0 in r:  # keyboard from fbterm → app
                data = os.read(0, 4096)
                if not data:
                    break
                os.write(master, data)
            if master in r:  # app output → screen
                try:
                    data = os.read(master, 65536)
                except OSError:
                    data = b""
                if not data:
                    break
                os.write(1, data)
            if touch.fd in r:
                try:
                    events = list(touch.read())
                except OSError:
                    events = []
                for ev in events:
                    if ev.type == ecodes.EV_ABS:
                        if ev.code == ecodes.ABS_X:
                            rx = ev.value
                        elif ev.code == ecodes.ABS_Y:
                            ry = ev.value
                    elif ev.type == ecodes.EV_KEY and ev.code == ecodes.BTN_TOUCH:
                        pressed = ev.value == 1
                    elif ev.type == ecodes.EV_SYN and ev.code == ecodes.SYN_REPORT:
                        col, row = raw_to_cell(rx, ry, cal, cols, rows)
                        if pressed and down_cell is None:
                            # finger down — defer: don't know yet if tap, swipe, or hold
                            down_cell = (col, row)
                            anchor_row = row
                            is_swipe = False
                            long_fired = False
                            down_at = time.monotonic()
                        elif pressed and down_cell is not None:
                            if not is_swipe and abs(row - down_cell[1]) >= tap_cells:
                                is_swipe = True
                            if is_swipe:
                                # one wheel notch per `scroll_cells` of travel.
                                # natural: finger DOWN (row+) reveals content above
                                # → wheel UP.
                                while row - anchor_row >= scroll_cells:
                                    emit(sgr_wheel(natural, col, row))
                                    anchor_row += scroll_cells
                                while anchor_row - row >= scroll_cells:
                                    emit(sgr_wheel(not natural, col, row))
                                    anchor_row -= scroll_cells
                        elif not pressed and down_cell is not None:
                            # A tap → left click, UNLESS it became a swipe or the
                            # long-press already emitted its right-click.
                            if not is_swipe and not long_fired:
                                emit(sgr_press(*down_cell))
                                emit(sgr_release(*down_cell))
                            down_cell = None
                            is_swipe = False
                            long_fired = False
    finally:
        termios.tcsetattr(0, termios.TCSADRAIN, old)
        with contextlib.suppress(OSError):
            os.close(master)
        with contextlib.suppress(OSError):
            os.waitpid(pid, 0)
    return 0


def calibrate(touch: InputDevice, cal_path: str) -> int:
    """Guide four corner taps and write a calibration file.

    Tap order: TOP-LEFT, TOP-RIGHT, BOTTOM-RIGHT, BOTTOM-LEFT. Each tap's raw
    (X, Y) is averaged between touch-down and touch-up.
    """
    corners = ["TOP-LEFT", "TOP-RIGHT", "BOTTOM-RIGHT", "BOTTOM-LEFT"]
    samples: list[tuple[int, int]] = []

    print("cyberdeck-touchd calibration — tap each corner as prompted.", flush=True)
    for name in corners:
        print(f"\n>>> Tap and release the {name} corner...", flush=True)
        xs: list[int] = []
        ys: list[int] = []
        touching = False
        rx = ry = 0
        while True:
            r, _, _ = select.select([touch.fd], [], [], None)
            if not r:
                continue
            for ev in touch.read():
                if ev.type == ecodes.EV_ABS:
                    if ev.code == ecodes.ABS_X:
                        rx = ev.value
                    elif ev.code == ecodes.ABS_Y:
                        ry = ev.value
                elif ev.type == ecodes.EV_KEY and ev.code == ecodes.BTN_TOUCH:
                    if ev.value == 1:
                        touching = True
                    elif ev.value == 0 and touching:
                        if xs and ys:
                            ax, ay = sum(xs) // len(xs), sum(ys) // len(ys)
                            samples.append((ax, ay))
                            print(f"    {name}: raw=({ax},{ay})", flush=True)
                            break
                        touching = False
                elif ev.type == ecodes.EV_SYN and touching:
                    xs.append(rx)
                    ys.append(ry)
            else:
                continue
            break
        time.sleep(0.4)  # debounce before the next corner

    tl, tr, br, bl = samples
    # Decide axis orientation from how raw coords move across the panel.
    dx_horiz = abs((tr[0] + br[0]) - (tl[0] + bl[0]))  # raw-X change L→R
    dy_horiz = abs((tr[1] + br[1]) - (tl[1] + bl[1]))  # raw-Y change L→R
    swap_xy = dy_horiz > dx_horiz  # if raw-Y tracks horizontal, axes are swapped

    def axis(idx, a, b, c, d):
        return [a[idx], b[idx], c[idx], d[idx]]

    if swap_xy:
        horiz = axis(1, tl, tr, br, bl)  # raw Y drives columns
        vert = axis(0, tl, tr, br, bl)  # raw X drives rows
    else:
        horiz = axis(0, tl, tr, br, bl)
        vert = axis(1, tl, tr, br, bl)

    left = (horiz[0] + horiz[3]) / 2  # TL,BL
    right = (horiz[1] + horiz[2]) / 2  # TR,BR
    top = (vert[0] + vert[1]) / 2  # TL,TR
    bottom = (vert[2] + vert[3]) / 2  # BR,BL

    cal = {
        "swap_xy": swap_xy,
        "invert_x": left > right,
        "invert_y": top > bottom,
        "x_min": int(min(left, right)),
        "x_max": int(max(left, right)),
        "y_min": int(min(top, bottom)),
        "y_max": int(max(top, bottom)),
    }
    os.makedirs(os.path.dirname(cal_path) or ".", exist_ok=True)
    with open(cal_path, "w") as fh:
        json.dump(cal, fh, indent=2)
    print(f"\nWrote calibration → {cal_path}:\n{json.dumps(cal, indent=2)}", flush=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--touch", help="touchscreen event device (default: auto-detect ADS7846)")
    ap.add_argument("--cal", default=DEFAULT_CAL, help=f"calibration file (default: {DEFAULT_CAL})")
    ap.add_argument("--calibrate", action="store_true", help="run interactive corner calibration")
    ap.add_argument("cmd", nargs=argparse.REMAINDER, help="-- command to run (the TUI)")
    args = ap.parse_args()

    touch = find_touch(args.touch)
    with contextlib.suppress(OSError):
        touch.grab()  # we are the sole consumer of touch events

    if args.calibrate:
        return calibrate(touch, args.cal)

    cmd = args.cmd
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        ap.error("no command given (use: -- <command> [args...])")
    return run_bridge(touch, args.cal, cmd)


if __name__ == "__main__":
    sys.exit(main())
