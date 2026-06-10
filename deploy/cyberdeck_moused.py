#!/usr/bin/env python3
"""Relative-pointer → SGR-mouse pty bridge for the CyberDeckOS TUI.

Companion to ``cyberdeck_touchd.py``. That bridge serves the SPI panel's
*absolute* resistive touchscreen; this one serves a *relative* pointer — a real
USB mouse or trackpad (e.g. the Crowview Note's built-in touchpad) on a normal
HDMI/DSI display.

A bare Linux console never forwards pointer events to the foreground app
(the kernel VT only speaks GPM, which Textual doesn't read), so the trackpad is
dead inside the TUI even though the kernel sees it on ``/dev/input/eventN``.
This bridge fixes that the same way the touch daemon does:

    keyboard ─▶ this bridge ──owns the pty──▶ cyberdeckos
                   ▲
        /dev/input/eventN (REL_X/REL_Y/wheel + buttons)

It spawns the app on a pty it controls, shuttles bytes both ways (keyboard in,
app output out), maintains a **virtual cursor** in terminal cells from the
relative deltas, and converts pointer activity into **SGR (1006) mouse** escape
sequences written into the app's pty. Textual then hovers widgets under the
pointer, clicks on button-down, and scrolls on wheel.

There is no arrow glyph (TUIs don't draw one) — the pointer's position shows as
the ``:hover`` highlight on whatever widget it's over.

Usage:
    cyberdeck_moused.py [--mouse DEV] [--sens F] -- <command> [args...]

Runs on the deck's system python3 (needs python3-evdev). No fbterm needed: a
normal display renders Textual fine; only the pointer needs bridging.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import os
import pty
import select
import signal
import struct
import sys
import termios
import tty

from evdev import InputDevice, ecodes, list_devices

# Cells of cursor travel per unit of relative motion. Trackpads/mice already
# apply their own acceleration, so 1:1 is a sane default; tune with --sens.
DEFAULT_SENS = 1.0


def find_mouse(explicit: str | None) -> InputDevice:
    if explicit:
        return InputDevice(explicit)
    candidates: list[InputDevice] = []
    for path in sorted(list_devices()):
        try:
            dev = InputDevice(path)
        except OSError:
            continue
        caps = dev.capabilities()
        rel = caps.get(ecodes.EV_REL, [])
        keys = caps.get(ecodes.EV_KEY, [])
        # A real pointer reports relative X/Y *and* has a left button (rules out
        # CEC / IR pseudo-"REL" devices and button-less virtual nodes).
        if ecodes.REL_X in rel and ecodes.REL_Y in rel and ecodes.BTN_LEFT in keys:
            candidates.append(dev)
        else:
            dev.close()
    for dev in candidates:  # prefer something that names itself a pointer
        if any(w in dev.name.lower() for w in ("mouse", "touchpad", "trackpad", "pointer")):
            return dev
    if candidates:
        return candidates[0]
    raise SystemExit("cyberdeck-moused: no relative pointer found (try --mouse /dev/input/eventN)")


def win_size(fd: int) -> tuple[int, int]:
    try:
        packed = fcntl.ioctl(fd, termios.TIOCGWINSZ, b"\0" * 8)
        rows, cols, _, _ = struct.unpack("HHHH", packed)
        if rows and cols:
            return rows, cols
    except OSError:
        pass
    return 40, 100


# ── SGR(1006) mouse encoders ──────────────────────────────────────────────────
def sgr(btn: int, col: int, row: int, press: bool = True) -> bytes:
    """Encode one SGR(1006) mouse report. ``btn`` already includes flag bits."""
    final = "M" if press else "m"
    return f"\x1b[<{btn};{col};{row}{final}".encode()


def run_bridge(mouse: InputDevice, sens: float, cmd: list[str], show_pointer: bool = True) -> int:
    rows, cols = win_size(1)

    pid, master = pty.fork()
    if pid == 0:  # child: stdin/out/err are the pty slave + controlling tty
        os.execvp(cmd[0], cmd)
        os._exit(127)

    # Parent owns the master end + the real tty (fds 0/1/2).
    fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    old = termios.tcgetattr(0)
    tty.setraw(0)  # pass keystrokes + app output through untouched

    def on_winch(_sig, _frm):
        nonlocal rows, cols
        rows, cols = win_size(0)
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    signal.signal(signal.SIGWINCH, on_winch)

    # Virtual cursor (float cell coords; start centred). We emit a motion report
    # only when the integer cell changes, so a slow drag doesn't flood Textual.
    cx = cols / 2.0
    cy = rows / 2.0
    last_cell = (int(cx) + 1, int(cy) + 1)
    ptr_col, ptr_row = last_cell
    left_down = False

    # Per-SYN_REPORT accumulators.
    dx = dy = 0
    wheel = wheel_hi = 0
    btn_events: list[tuple[int, int]] = []

    def emit(seq: bytes) -> None:
        os.write(master, seq)

    def park_cursor() -> None:
        # The visible pointer IS the terminal's hardware cursor: re-show (?25h)
        # and park it at the pointer cell. Textual hides + repositions the cursor
        # on every frame, so we re-assert after each app flush and on every move.
        if show_pointer:
            os.write(1, f"\x1b[?25h\x1b[{ptr_row};{ptr_col}H".encode())

    try:
        while True:
            r, _, _ = select.select([0, master, mouse.fd], [], [])
            if 0 in r:  # keyboard → app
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
                park_cursor()  # re-assert the pointer after the app's frame
            if mouse.fd in r:
                try:
                    events = list(mouse.read())
                except OSError:
                    events = []
                for ev in events:
                    if ev.type == ecodes.EV_REL:
                        if ev.code == ecodes.REL_X:
                            dx += ev.value
                        elif ev.code == ecodes.REL_Y:
                            dy += ev.value
                        elif ev.code == ecodes.REL_WHEEL:
                            wheel += ev.value
                        elif ev.code == getattr(ecodes, "REL_WHEEL_HI_RES", -1):
                            wheel_hi += ev.value
                    elif ev.type == ecodes.EV_KEY and ev.code in (
                        ecodes.BTN_LEFT,
                        ecodes.BTN_RIGHT,
                        ecodes.BTN_MIDDLE,
                    ):
                        btn_events.append((ev.code, ev.value))
                    elif ev.type == ecodes.EV_SYN and ev.code == ecodes.SYN_REPORT:
                        if dx or dy:
                            cx = min(cols - 1, max(0, cx + dx * sens))
                            cy = min(rows - 1, max(0, cy + dy * sens))
                            dx = dy = 0
                        col, row = int(cx) + 1, int(cy) + 1

                        # Buttons fire at the cursor's current cell.
                        for code, val in btn_events:
                            mapped = {
                                ecodes.BTN_LEFT: 0,
                                ecodes.BTN_MIDDLE: 1,
                                ecodes.BTN_RIGHT: 2,
                            }[code]
                            if code == ecodes.BTN_LEFT:
                                left_down = val == 1
                            emit(sgr(mapped, col, row, press=val == 1))
                        btn_events = []

                        if (col, row) != last_cell:
                            # 32 = motion flag; +0 left held (drag), +3 no button.
                            emit(sgr(32 + (0 if left_down else 3), col, row))
                            last_cell = (col, row)
                            ptr_col, ptr_row = col, row
                            park_cursor()  # move the visible pointer immediately

                        # Prefer notch wheel; fall back to hi-res (120/notch).
                        notches = wheel
                        if not notches and wheel_hi:
                            notches = wheel_hi // 120
                            wheel_hi -= notches * 120
                        while notches >= 1:
                            emit(sgr(64, col, row))  # wheel up
                            notches -= 1
                        while notches <= -1:
                            emit(sgr(65, col, row))  # wheel down
                            notches += 1
                        wheel = 0
    finally:
        termios.tcsetattr(0, termios.TCSADRAIN, old)
        with contextlib.suppress(OSError):
            os.close(master)
        with contextlib.suppress(OSError):
            os.waitpid(pid, 0)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mouse", help="pointer event device (default: auto-detect a relative mouse)")
    ap.add_argument(
        "--sens",
        type=float,
        default=DEFAULT_SENS,
        help=f"cells per motion unit (default: {DEFAULT_SENS})",
    )
    ap.add_argument(
        "--no-pointer",
        action="store_true",
        help="don't park the hardware cursor as a visible pointer",
    )
    ap.add_argument("cmd", nargs=argparse.REMAINDER, help="-- command to run (the TUI)")
    args = ap.parse_args()

    mouse = find_mouse(args.mouse)
    with contextlib.suppress(OSError):
        mouse.grab()  # we are the sole consumer of pointer events

    cmd = args.cmd
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        ap.error("no command given (use: -- <command> [args...])")
    return run_bridge(mouse, max(0.05, args.sens), cmd, show_pointer=not args.no_pointer)


if __name__ == "__main__":
    sys.exit(main())
