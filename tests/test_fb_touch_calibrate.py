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
