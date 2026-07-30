# Tests — fb HMI touch calibration math (pure; verified against raw_to_pixel)

from __future__ import annotations

import itertools

import pytest

from deploy.fb_touch_calibrate import _targets, fit_axis, solve_cal
from src.fb.input import raw_to_pixel

PANEL = (320, 240)
INSET = 28


def _inverse(px: int, py: int, cal: dict, width: int, height: int) -> tuple[int, int]:
    """Raw device (x, y) that a ground-truth *cal* would map to pixel (px, py)."""
    xspan = cal["x_max"] - cal["x_min"]
    yspan = cal["y_max"] - cal["y_min"]
    nx = px / (width - 1)
    ny = py / (height - 1)
    if cal["invert_x"]:
        nx = 1.0 - nx
    if cal["invert_y"]:
        ny = 1.0 - ny
    post_x = cal["x_min"] + nx * xspan  # value the model sees on its X channel
    post_y = cal["y_min"] + ny * yspan
    # raw_to_pixel swaps device (x, y) -> (y, x) before applying x/y spans
    return (
        (int(round(post_y)), int(round(post_x)))
        if cal["swap_xy"]
        else (
            int(round(post_x)),
            int(round(post_y)),
        )
    )


def _ground_truth(swap: bool, inv_x: bool, inv_y: bool) -> dict:
    return {
        "swap_xy": swap,
        "invert_x": inv_x,
        "invert_y": inv_y,
        "x_min": 504,
        "x_max": 3768,
        "y_min": 395,
        "y_max": 3746,
    }


@pytest.mark.parametrize(
    ("swap", "inv_x", "inv_y"), list(itertools.product([False, True], repeat=3))
)
def test_solve_cal_round_trips(swap: bool, inv_x: bool, inv_y: bool) -> None:
    width, height = PANEL
    truth = _ground_truth(swap, inv_x, inv_y)
    # Simulate the raw sample each corner target would produce under `truth`.
    samples = [_inverse(px, py, truth, width, height) for px, py in _targets(width, height, INSET)]

    cal = solve_cal(samples, PANEL, INSET)
    assert cal["swap_xy"] == swap

    # The recovered cal must map each target back to (near) its pixel...
    for (px, py), raw in zip(_targets(width, height, INSET), samples, strict=True):
        gx, gy = raw_to_pixel(raw[0], raw[1], cal, width, height)
        assert abs(gx - px) <= 1 and abs(gy - py) <= 1

    # ...and extrapolate to the true screen edges at the corners.
    corner_raw = _inverse(0, 0, truth, width, height)
    gx, gy = raw_to_pixel(corner_raw[0], corner_raw[1], cal, width, height)
    assert gx <= 1 and gy <= 1
    corner_raw = _inverse(width - 1, height - 1, truth, width, height)
    gx, gy = raw_to_pixel(corner_raw[0], corner_raw[1], cal, width, height)
    assert gx >= width - 2 and gy >= height - 2


def test_fit_axis_basic_and_inverted() -> None:
    # raw grows with pixel: 500@px0-ish .. 3800@edge, no inversion
    lo, hi, inv = fit_axis(600, 28, 3700, 291, 319)
    assert inv is False and lo < hi
    # raw shrinks as pixel grows -> inverted
    lo, hi, inv = fit_axis(3700, 28, 600, 291, 319)
    assert inv is True and lo < hi


def test_fit_axis_degenerate_is_safe() -> None:
    lo, hi, inv = fit_axis(1000, 28, 1000, 291, 319)  # no raw movement
    assert lo < hi and inv is False


def test_solve_cal_requires_four_samples() -> None:
    with pytest.raises(ValueError, match="4 corner samples"):
        solve_cal([(1, 1), (2, 2)], PANEL, INSET)


# --- stray-tap rejection ------------------------------------------------------


def test_blip_is_not_a_tap():
    """One spurious SYN frame used to consume a calibration target silently."""
    from deploy.fb_touch_calibrate import _tap_qualifies

    assert _tap_qualifies(1, 0.20, 10) is False  # single frame
    assert _tap_qualifies(2, 0.20, 10) is False  # still a blip


def test_brush_is_not_a_tap():
    from deploy.fb_touch_calibrate import _tap_qualifies

    assert _tap_qualifies(8, 0.02, 10) is False  # 20 ms contact
    assert _tap_qualifies(20, 0.50, 900) is False  # dragged across the panel


def test_deliberate_tap_is_accepted():
    from deploy.fb_touch_calibrate import _tap_qualifies

    assert _tap_qualifies(8, 0.15, 60) is True


def test_thresholds_are_reachable_by_a_human():
    """Guard against tightening these into something nobody can satisfy."""
    from deploy import fb_touch_calibrate as cal

    assert cal.TAP_MIN_SECONDS <= 0.10  # a quick tap is ~80-150 ms
    assert cal.TAP_MIN_SAMPLES <= 6  # ADS7846 reports fast; 4 is ~a few ms
    assert cal.TAP_SETTLE_SECONDS >= 0.25  # long enough to swallow a bounce
    assert cal.TAP_SETTLE_SECONDS <= 1.0  # short enough not to feel broken


# --- visual feedback ----------------------------------------------------------


def test_target_states_use_distinct_colours():
    """Grey until touched, colour on contact, filled halo on accept.

    A calibration tap has no tactile feedback and the settle window is dead time,
    so the target itself has to say what the panel is seeing.
    """
    from unittest.mock import MagicMock

    from deploy.fb_touch_calibrate import (
        TARGET_ACCEPTED,
        TARGET_HOOKED,
        TARGET_READY,
        TARGET_WAIT,
        _draw_target,
    )

    seen = {}
    for state in (TARGET_READY, TARGET_HOOKED, TARGET_ACCEPTED, TARGET_WAIT):
        fb, canvas, font = MagicMock(width=320, height=240), MagicMock(), MagicMock()
        _draw_target(fb, canvas, font, 100, 100, "tap", state)
        # The ring colour is the outline= of the first ellipse drawn.
        ellipses = [c for c in canvas.draw.ellipse.call_args_list]
        seen[state] = ellipses[0].kwargs.get("outline")
        assert fb.blit_full.called, f"{state} must actually paint"

    # An ARMED target must never be grey — colour means "tap me". Grey is only
    # for the settle window, when input is deliberately ignored.
    assert seen[TARGET_READY] != seen[TARGET_WAIT], "armed target looks like a dead one"
    assert seen[TARGET_READY] == seen[TARGET_READY]
    assert seen[TARGET_HOOKED] != seen[TARGET_READY], "contact is not distinguishable"


def test_accepted_target_draws_the_extra_halo():
    from unittest.mock import MagicMock

    from deploy.fb_touch_calibrate import TARGET_ACCEPTED, TARGET_HOOKED, _draw_target

    counts = {}
    for state in (TARGET_HOOKED, TARGET_ACCEPTED):
        fb, canvas, font = MagicMock(width=320, height=240), MagicMock(), MagicMock()
        _draw_target(fb, canvas, font, 100, 100, "tap", state)
        counts[state] = canvas.draw.ellipse.call_count
    assert counts[TARGET_ACCEPTED] > counts[TARGET_HOOKED]


def test_armed_target_is_never_grey():
    """Colour means "tap me"; grey means "not accepting input".

    The first version had this inverted — targets sat grey until touched, so the
    user faced a screen of grey circles and bars with nothing indicating it was
    waiting on them.
    """
    from unittest.mock import MagicMock

    from deploy.fb_touch_calibrate import TARGET_READY, TARGET_WAIT, _draw_target
    from src.fb.colors import resolve_color

    muted = resolve_color("muted")

    fb, canvas, font = MagicMock(width=320, height=240), MagicMock(), MagicMock()
    _draw_target(fb, canvas, font, 100, 100, "tap", TARGET_READY)
    armed = canvas.draw.ellipse.call_args_list[0].kwargs.get("outline")
    assert armed != muted, "an armed target must not be grey"

    fb, canvas, font = MagicMock(width=320, height=240), MagicMock(), MagicMock()
    _draw_target(fb, canvas, font, 100, 100, "tap", TARGET_WAIT)
    waiting = canvas.draw.ellipse.call_args_list[0].kwargs.get("outline")
    assert waiting == muted, "the settle window should read as grey"


def test_crosshair_matches_the_ring_colour():
    """A grey cross around a coloured ring reads as broken."""
    from unittest.mock import MagicMock

    from deploy.fb_touch_calibrate import TARGET_READY, _draw_target

    fb, canvas, font = MagicMock(width=320, height=240), MagicMock(), MagicMock()
    _draw_target(fb, canvas, font, 100, 100, "tap", TARGET_READY)
    ring = canvas.draw.ellipse.call_args_list[0].kwargs.get("outline")
    lines = [c.kwargs.get("fill") for c in canvas.draw.line.call_args_list]
    assert lines and all(c == ring for c in lines), "crosshair must match the ring"


def test_verify_does_not_pay_the_calibration_settle():
    """Verify has no targets to overrun, so it must not eat the 0.45s dead time.

    With the calibration settle applied, each verify tap took ~1s to paint its
    dot and taps could be made faster than the tool responded.
    """
    import inspect

    from deploy import fb_touch_calibrate as cal

    assert cal.VERIFY_SETTLE_SECONDS < cal.TAP_SETTLE_SECONDS
    assert cal.VERIFY_SETTLE_SECONDS <= 0.10, "verify must feel immediate"
    assert "VERIFY_SETTLE_SECONDS" in inspect.getsource(cal._verify)


def test_settle_is_a_parameter_not_a_constant():
    """The window is per-caller: calibration needs it, verify does not."""
    import inspect

    from deploy import fb_touch_calibrate as cal

    params = inspect.signature(cal._collect_tap).parameters
    assert "settle" in params
    assert params["settle"].default == cal.TAP_SETTLE_SECONDS
