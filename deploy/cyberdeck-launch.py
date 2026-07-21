#!/usr/bin/env python3
"""Self-detecting launcher for the CyberDeckOS TUI.

Replaces the hand-picked launch commands. It inspects the framebuffer and the
input devices, decides how the TUI should run, and execs the right stack:

  panel    small fbdev (e.g. 480x320 ILI9486 SPI) + a resistive touchscreen
           → fbterm (to render Textual on the fbcon) wrapping the touch bridge
           (cyberdeck_touchd.py: ADS7846 → SGR mouse), with SPI-friendly env.
  desktop  a normal display + a relative pointer (e.g. the Crowview Note's
           trackpad) → the mouse bridge (cyberdeck_moused.py: trackpad → SGR
           mouse + visible cursor). No fbterm — a real display renders directly.
  bare     neither detected → run the app straight (headless / dev shells).

The app flexes its own layout to the terminal size, so this only has to choose
the input/render plumbing, not the look.

Usage:
    cyberdeck-launch.py [--mode panel|desktop|bare] [--app PATH] [--dry-run]

Runs on the deck's system python3 (uses python3-evdev for detection, same as the
bridges). Suitable as a systemd ExecStart on a tty, or run by hand from a shell.
"""

from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_APP = os.environ.get("CYBERDECK_APP", "/opt/cyberdeck-tui/.venv/bin/cyberdeckos")
TOUCHD = os.path.join(HERE, "cyberdeck_touchd.py")
MOUSED = os.path.join(HERE, "cyberdeck_moused.py")
SYS_PYTHON = "/usr/bin/python3"
FBTERM = "/usr/bin/fbterm"
# A console framebuffer at/under this width is the small SPI panel, not an HDMI
# display — the trigger for the fbterm render path.
PANEL_MAX_FB_WIDTH = 800


def fb_width() -> int | None:
    """Width (px) of the console framebuffer, or None if there's no fbdev."""
    try:
        with open("/sys/class/graphics/fb0/virtual_size") as fh:
            return int(fh.read().strip().split(",")[0])
    except (OSError, ValueError):
        return None


def detect_inputs() -> tuple[bool, bool]:
    """Return (has_touchscreen, has_relative_pointer) via evdev.

    Mirrors the bridges' own device detection so the launcher's choice always
    matches what the bridge would then grab.
    """
    try:
        from evdev import InputDevice, ecodes, list_devices
    except ImportError:
        return False, False

    has_touch = has_mouse = False
    for path in list_devices():
        try:
            dev = InputDevice(path)
        except OSError:
            continue
        try:
            caps = dev.capabilities()
            abs_codes = [c for c, _ in caps.get(ecodes.EV_ABS, [])]
            rel_codes = caps.get(ecodes.EV_REL, [])
            keys = caps.get(ecodes.EV_KEY, [])
            name = dev.name or ""
            if ecodes.ABS_X in abs_codes and (
                ecodes.BTN_TOUCH in keys or "ADS7846" in name or "touch" in name.lower()
            ):
                has_touch = True
            if ecodes.REL_X in rel_codes and ecodes.REL_Y in rel_codes and ecodes.BTN_LEFT in keys:
                has_mouse = True
        finally:
            dev.close()
    return has_touch, has_mouse


def choose_mode() -> str:
    has_touch, has_mouse = detect_inputs()
    fbw = fb_width()
    small_fb = fbw is not None and fbw <= PANEL_MAX_FB_WIDTH
    if has_touch and small_fb:
        return "panel"
    if has_mouse:
        return "desktop"
    if has_touch:
        return "panel"
    return "bare"


def build_command(mode: str, app: str) -> tuple[list[str], dict[str, str]]:
    """Return (argv, extra_env) for the chosen mode."""
    env: dict[str, str] = {}
    if mode == "panel":
        env["TEXTUAL_ANIMATIONS"] = "none"  # the slow SPI panel can't afford them
        # This panel's fbterm only renders the 8 BASE ANSI colors (+ bold for the
        # bright variants). Its 256-colour cube shows teal/grey, and truecolor and
        # the 90-97 bright codes show grey. So force 16-colour output with
        # TERM=xterm (Rich/Textual -> "standard"); the green theme then emits
        # \e[1;32m (bold ANSI green), the one thing this glass renders as true green.
        argv = [
            FBTERM, "--cursor-interval=0", "--",
            SYS_PYTHON, TOUCHD, "--",
            "/usr/bin/env", "TERM=xterm", app,
        ]
    elif mode == "desktop":
        argv = [SYS_PYTHON, MOUSED, "--", app]
    else:
        argv = [app]
    return argv, env


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--mode", choices=["panel", "desktop", "bare"], help="force a mode (skip detection)"
    )
    ap.add_argument(
        "--app", default=DEFAULT_APP, help=f"the TUI executable (default: {DEFAULT_APP})"
    )
    ap.add_argument(
        "--dry-run", action="store_true", help="print the decision + command, don't exec"
    )
    args = ap.parse_args()

    mode = args.mode or choose_mode()
    argv, env = build_command(mode, args.app)

    if args.dry_run:
        has_touch, has_mouse = detect_inputs()
        print(f"fb_width={fb_width()} touch={has_touch} mouse={has_mouse}")
        print(f"mode={mode}")
        print("env:", " ".join(f"{k}={v}" for k, v in env.items()) or "(none)")
        print("exec:", " ".join(argv))
        return 0

    os.environ.update(env)
    try:
        os.execvp(argv[0], argv)
    except OSError as exc:
        print(f"cyberdeck-launch: failed to exec {argv[0]}: {exc}", file=sys.stderr)
        return 127


if __name__ == "__main__":
    sys.exit(main())
