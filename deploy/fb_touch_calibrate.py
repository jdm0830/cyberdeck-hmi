# CyberDeck fb HMI — on-glass touch calibration

"""Guided touch calibration that renders its targets on ``/dev/fb0``.

The deck's fb HMI owns the framebuffer directly, so the terminal-text
calibration in ``cyberdeck_touchd.py`` can't prompt the user — there is no
console to print to. This tool draws a crosshair target at four **known** inset
pixel positions, one at a time, collects the raw ADC sample for each tap, and
fits the exact model :func:`src.fb.input.raw_to_pixel` consumes
(``swap_xy`` / ``invert_x`` / ``invert_y`` / ``x_min`` … ``y_max``). Because the
targets sit at known pixels (not assumed to be the panel's physical corners),
the fit *extrapolates* correctly to the screen edges instead of compressing the
usable range.

It writes ``/etc/cyberdeck/touch-cal.json`` (backing up any existing file) and
then drops into a live verify mode: each tap paints a dot where the new
calibration maps it, so you can confirm before walking away. ``esc`` (deck
button) finishes verify / aborts.

Usage on the deck (fb HMI / fbterm down, fbcon unbound — see
``docs/fb-hmi-terminal.md``)::

    ./.venv/bin/python -m deploy.fb_touch_calibrate
    ./.venv/bin/python -m deploy.fb_touch_calibrate --inset 28

The pure fit helpers (:func:`fit_axis`, :func:`solve_cal`) have no device or
framebuffer dependency and are unit-tested against ``raw_to_pixel``.
"""

from __future__ import annotations

import argparse
import contextlib

# Corner order the user is prompted through; also the order solve_cal expects.
CORNERS = ("TOP-LEFT", "TOP-RIGHT", "BOTTOM-RIGHT", "BOTTOM-LEFT")


# ── pure calibration math (unit-tested, no I/O) ──────────────────────────────


def fit_axis(raw_a: float, px_a: int, raw_b: float, px_b: int, size: int) -> tuple[int, int, bool]:
    """Fit one axis of the ``raw_to_pixel`` model from two (raw, pixel) points.

    Returns ``(lo, hi, invert)`` where ``lo``/``hi`` are the raw values that map
    to pixel 0 and pixel ``size`` (the ``x_min``/``x_max`` span), and ``invert``
    is set when raw *decreases* as the pixel coordinate increases. Solved by
    extending the line through the two calibration taps out to both screen
    edges, so inset targets still yield an edge-to-edge mapping.
    """
    if px_b == px_a or raw_b == raw_a:  # degenerate input — avoid divide-by-zero
        return int(round(raw_a)), int(round(raw_a)) + 1, False
    slope = (raw_b - raw_a) / (px_b - px_a)  # raw units per pixel
    raw_at_0 = raw_a - px_a * slope
    raw_at_size = raw_a + (size - px_a) * slope
    invert = raw_at_0 > raw_at_size
    lo, hi = sorted((raw_at_0, raw_at_size))
    return int(round(lo)), int(round(hi)), invert


def solve_cal(
    samples: list[tuple[int, int]], size: tuple[int, int], inset: int
) -> dict[str, object]:
    """Build a calibration dict from four corner samples (TL, TR, BR, BL).

    ``samples`` are raw ``(x, y)`` averages in the :data:`CORNERS` order.
    ``size`` is ``(width, height)`` in pixels; ``inset`` is how far each target
    sits from the panel edge. The horizontal/vertical raw source is chosen by
    whichever raw axis actually tracks that screen direction (so a 90°-rotated
    panel is detected as ``swap_xy``).
    """
    if len(samples) != 4:
        raise ValueError(f"need 4 corner samples, got {len(samples)}")
    tl, tr, br, bl = samples
    width, height = size
    # Does raw-X or raw-Y move as the tap goes left→right? The bigger delta wins.
    dx_horiz = abs((tr[0] + br[0]) - (tl[0] + bl[0]))
    dy_horiz = abs((tr[1] + br[1]) - (tl[1] + bl[1]))
    swap_xy = dy_horiz > dx_horiz
    h = 1 if swap_xy else 0  # raw index that drives columns
    v = 0 if swap_xy else 1  # raw index that drives rows
    raw_left = (tl[h] + bl[h]) / 2
    raw_right = (tr[h] + br[h]) / 2
    raw_top = (tl[v] + tr[v]) / 2
    raw_bottom = (br[v] + bl[v]) / 2
    x_min, x_max, invert_x = fit_axis(raw_left, inset, raw_right, width - 1 - inset, width - 1)
    y_min, y_max, invert_y = fit_axis(raw_top, inset, raw_bottom, height - 1 - inset, height - 1)
    return {
        "swap_xy": swap_xy,
        "invert_x": invert_x,
        "invert_y": invert_y,
        "x_min": x_min,
        "x_max": x_max,
        "y_min": y_min,
        "y_max": y_max,
    }


# ── on-glass driver (deck only: needs /dev/fb0 + evdev) ──────────────────────


# Target states. COLOUR MEANS ACTIONABLE, grey means do not touch yet — a target
# you are meant to tap must never be grey, or the user is left staring at a dead-
# looking screen wondering whether the tool has hung.
#   ready     accent          "armed — tap this now"
#   hooked    accent2         "contact, collecting"
#   accepted  accent2 + halo  "got it, lift off"
#   wait      grey            "settling, input ignored"  (only between targets)
TARGET_READY = "ready"
TARGET_HOOKED = "hooked"
TARGET_ACCEPTED = "accepted"
TARGET_WAIT = "wait"


def _draw_target(  # noqa: ANN001
    fb, canvas, font, px: int, py: int, prompt: str, state: str = TARGET_READY
) -> None:
    """Paint a crosshair + ring target at (px, py) with a prompt, and blit.

    *state* colours the whole target, crosshair included. An armed target is
    ACCENT, not grey: colour means "tap me". Grey is reserved for the settle
    window between targets, when input is being deliberately ignored.
    """
    from src.fb.colors import resolve_color

    w, h = fb.width, fb.height
    bg = resolve_color("bg")
    muted = resolve_color("muted")
    text = resolve_color("text")
    if state == TARGET_WAIT:
        ring = muted  # grey ONLY here: settling, not accepting input
    elif state in (TARGET_HOOKED, TARGET_ACCEPTED):
        ring = resolve_color("accent2")
    else:
        ring = resolve_color("accent")  # armed and waiting for the tap
    canvas.fill_rect(0, 0, w, h, bg)
    draw = canvas.draw
    # Crosshair takes the state colour too — a grey cross around a coloured ring
    # reads as broken. Full-length so the eye is led straight to the target.
    draw.line((0, py, w, py), fill=ring, width=1)
    draw.line((px, 0, px, h), fill=ring, width=1)
    r = 16
    draw.ellipse((px - r, py - r, px + r, py + r), outline=ring, width=3)
    draw.ellipse((px - 3, py - 3, px + 3, py + 3), fill=ring)
    # A filled halo on accept, so "registered" reads at a glance from arm's length.
    if state == TARGET_ACCEPTED:
        draw.ellipse((px - r - 5, py - r - 5, px + r + 5, py + r + 5), outline=ring, width=2)
    # prompt, centred, kept clear of the target
    bb = draw.textbbox((0, 0), prompt, font=font)
    tx = (w - (bb[2] - bb[0])) // 2
    ty = h // 2 - 8 if py > h // 2 else h // 2
    draw.text((tx, ty), prompt, font=font, fill=text)
    fb.blit_full(canvas.to_rgb565())


# A resistive panel bounces, and a calibration target is easy to brush past with
# a stray finger. Without these floors ONE spurious SYN frame counted as a tap and
# silently consumed a target — the fit is then built from a point the user never
# aimed at, and the whole calibration is quietly wrong.
TAP_MIN_SAMPLES = 4  # a single-frame blip is not a tap
TAP_MIN_SECONDS = 0.05  # neither is a contact shorter than 50 ms
TAP_MAX_SPREAD = 400  # raw ADC units; wider means a drag, not a point
TAP_SETTLE_SECONDS = 0.45  # ignore everything for this long after accepting one
# Verify mode has NO targets to overrun — a stray tap there paints a dot and
# costs nothing, so it does not want the settle window. At 0.45 s each tap felt
# like a second of lag and taps could be made faster than dots appeared.
VERIFY_SETTLE_SECONDS = 0.05


def _tap_qualifies(n_samples: int, duration: float, spread: int) -> bool:
    """Is a completed press a deliberate tap on a target?

    Pure decision logic, split out so it is testable without a touchscreen.
    """
    return (
        n_samples >= TAP_MIN_SAMPLES
        and duration >= TAP_MIN_SECONDS
        and spread <= TAP_MAX_SPREAD
    )


def _collect_tap(  # noqa: ANN001
    touch, buttons=None, on_state=None, settle: float = TAP_SETTLE_SECONDS
) -> tuple[int, int] | None:
    """Block until one *deliberate* press+release; return the averaged raw (x, y).

    Rejects blips, brushes and drags (see :func:`_tap_qualifies`) and then ignores
    input for :data:`TAP_SETTLE_SECONDS`, so a release bounce or a stray second
    tap cannot fall through onto the next target.

    ``on_state(state)`` is called as the target changes between ready / hooked /
    accepted / wait, so the UI can show that a tap landed — there is no tactile
    feedback on this panel and the settle window is deliberately dead time.

    *settle* is how long input is ignored after an accepted tap. It exists so a
    release bounce cannot fall through onto the NEXT calibration target; verify
    mode has no targets and passes :data:`VERIFY_SETTLE_SECONDS` instead.

    Returns ``None`` if ``esc`` is pressed on the buttons device (abort).
    """
    import selectors
    import time

    def _state(name: str) -> None:
        if on_state is not None:
            on_state(name)

    from evdev import ecodes

    sel = selectors.DefaultSelector()
    sel.register(touch.fd, selectors.EVENT_READ, "touch")
    if buttons is not None:
        sel.register(buttons.fd, selectors.EVENT_READ, "buttons")
    xs: list[int] = []
    ys: list[int] = []
    rx = ry = 0
    touching = False
    started = 0.0
    while True:
        for key, _ in sel.select():
            dev = touch if key.data == "touch" else buttons
            for ev in dev.read():
                if key.data == "buttons":
                    if ev.type == ecodes.EV_KEY and ev.code == ecodes.KEY_ESC and ev.value == 1:
                        return None
                    continue
                if ev.type == ecodes.EV_ABS and ev.code == ecodes.ABS_X:
                    rx = ev.value
                elif ev.type == ecodes.EV_ABS and ev.code == ecodes.ABS_Y:
                    ry = ev.value
                elif ev.type == ecodes.EV_KEY and ev.code == ecodes.BTN_TOUCH:
                    if ev.value == 1 and not touching:
                        started = time.monotonic()
                        _state(TARGET_HOOKED)  # colour up: contact seen
                    elif ev.value == 0 and touching and not xs:
                        _state(TARGET_READY)  # lifted with nothing — re-arm
                    touching = ev.value == 1
                elif ev.type == ecodes.EV_SYN and ev.code == ecodes.SYN_REPORT:
                    if touching:
                        xs.append(rx)
                        ys.append(ry)
                    elif xs and ys:
                        duration = time.monotonic() - started if started else 0.0
                        spread = max(max(xs) - min(xs), max(ys) - min(ys))
                        if _tap_qualifies(len(xs), duration, spread):
                            result = (sum(xs) // len(xs), sum(ys) // len(ys))
                            # Show the accept BEFORE the settle drain, so the dead
                            # time reads as confirmation rather than a hang.
                            _state(TARGET_ACCEPTED)
                            # Grey for the settle window so "do not tap yet" is
                            # visible rather than implied by an unresponsive UI.
                            _state(TARGET_WAIT)
                            if settle > 0:
                                _drain(sel, touch, buttons, settle)
                            return result
                        # Not a real tap. Drop it, drop back to grey, and keep
                        # waiting on this target rather than advancing on a brush.
                        xs.clear()
                        ys.clear()
                        started = 0.0
                        _state(TARGET_READY)  # rejected: re-arm, still tappable


def _drain(sel, touch, buttons, seconds: float) -> None:  # noqa: ANN001
    """Swallow all input for *seconds* so a bounce cannot hit the next target."""
    import time

    end = time.monotonic() + seconds
    while True:
        remaining = end - time.monotonic()
        if remaining <= 0:
            return
        for key, _ in sel.select(timeout=remaining):
            dev = touch if key.data == "touch" else buttons
            with contextlib.suppress(OSError):
                for _ev in dev.read():
                    pass


def _targets(width: int, height: int, inset: int) -> list[tuple[int, int]]:
    """Target pixel positions in CORNERS order (TL, TR, BR, BL)."""
    return [
        (inset, inset),
        (width - 1 - inset, inset),
        (width - 1 - inset, height - 1 - inset),
        (inset, height - 1 - inset),
    ]


def _backup_and_write(cal: dict, cal_path: str) -> None:
    import json
    import os
    import shutil

    os.makedirs(os.path.dirname(cal_path) or ".", exist_ok=True)
    if os.path.exists(cal_path):
        shutil.copy2(cal_path, cal_path + ".bak")
    with open(cal_path, "w") as fh:
        json.dump(cal, fh, indent=2)
        fh.write("\n")


def _verify(fb, canvas, font, touch, buttons, cal) -> None:  # noqa: ANN001
    """Live check: each tap paints a dot where the new cal maps it; esc ends."""
    from src.fb.colors import resolve_color
    from src.fb.input import raw_to_pixel

    bg, accent, text = resolve_color("bg"), resolve_color("accent"), resolve_color("text")
    canvas.fill_rect(0, 0, fb.width, fb.height, bg)
    msg = "VERIFY - tap around; esc to finish"
    canvas.draw.text((10, 6), msg, font=font, fill=text)
    fb.blit_full(canvas.to_rgb565())
    while True:
        raw = _collect_tap(touch, buttons, settle=VERIFY_SETTLE_SECONDS)
        if raw is None:
            return
        px, py = raw_to_pixel(raw[0], raw[1], cal, fb.width, fb.height)
        canvas.draw.ellipse((px - 5, py - 5, px + 5, py + 5), fill=accent)
        fb.blit_full(canvas.to_rgb565())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="fb HMI on-glass touch calibration")
    parser.add_argument("--cal", default="/etc/cyberdeck/touch-cal.json", help="output cal file")
    parser.add_argument("--inset", type=int, default=28, help="target inset from the edge (px)")
    parser.add_argument("--no-verify", action="store_true", help="skip the live verify pass")
    args = parser.parse_args(argv)

    from src.fb.canvas import Canvas
    from src.fb.compositor import _load_font
    from src.fb.framebuffer import FrameBuffer
    from src.fb.input import open_devices

    fb = FrameBuffer()
    touch, buttons = open_devices()
    if touch is None:
        print("no touchscreen found (ADS7846) — cannot calibrate", flush=True)
        fb.close()
        return 2
    canvas = Canvas(fb.width, fb.height)
    font = _load_font(15)
    try:
        samples: list[tuple[int, int]] = []
        for (px, py), name in zip(_targets(fb.width, fb.height, args.inset), CORNERS, strict=True):
            prompt = f"Tap the target: {name}"
            _draw_target(fb, canvas, font, px, py, prompt, TARGET_READY)

            # Repaint on every state change so the target is grey until the panel
            # reports contact, colours while the touch is being collected, and
            # fills on accept. Without it the settle window looks like a hang and
            # a rejected brush looks identical to a missed tap.
            def _repaint(state: str, _px: int = px, _py: int = py, _p: str = prompt) -> None:
                _draw_target(fb, canvas, font, _px, _py, _p, state)

            raw = _collect_tap(touch, buttons, on_state=_repaint)
            if raw is None:
                print("aborted", flush=True)
                return 1
            print(f"{name}: raw={raw}", flush=True)
            samples.append(raw)
        cal = solve_cal(samples, (fb.width, fb.height), args.inset)
        _backup_and_write(cal, args.cal)
        print(f"wrote {args.cal}: {cal}", flush=True)
        if not args.no_verify:
            _verify(fb, canvas, font, touch, buttons, cal)
        return 0
    finally:
        if touch is not None:
            touch.close()
        if buttons is not None:
            buttons.close()
        fb.close()


if __name__ == "__main__":
    raise SystemExit(main())
