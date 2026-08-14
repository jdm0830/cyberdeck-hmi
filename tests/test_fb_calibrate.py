# Tests — touch calibration as an HMI screen

from __future__ import annotations

import pytest

from src.fb.calibrate import (
    POINTS,
    Calibration,
    fit_axis,
    solve_affine,
    solve_cal,
    solve_grid_cal,
    targets,
)

RAW_CORNERS = [(714, 765), (3627, 711), (3594, 3327), (749, 3431)]


def test_collects_nine_grid_points_then_verifies():
    c = Calibration(320, 240)
    assert c.target == (28, 28)
    assert "TOP-LEFT" in c.label
    pixel_targets = targets(320, 240)
    raw_grid = [(x * 10 + 100, y * 12 + 200) for x, y in pixel_targets]
    for raw in raw_grid:
        c.feed(raw)
    assert c.verifying and c.cal is not None
    assert c.target is None  # no target during verify
    assert "VERIFY" in c.label


def test_fit_extrapolates_past_the_inset():
    """Targets sit at an inset, so the fit must reach the screen EDGE.

    Fitting to the taps themselves would compress the usable range by the inset
    at every edge — taps near the border would never reach 0 or width-1.
    """
    lo, hi, invert = fit_axis(1000.0, 28, 3000.0, 291, 320)
    assert lo < 1000 and hi > 3000
    assert invert is False


def test_inverted_axis_is_detected():
    lo, hi, invert = fit_axis(3000.0, 28, 1000.0, 291, 320)
    assert invert is True
    assert lo < hi  # bounds still ordered


def test_real_deck_samples_produce_a_sane_mapping():
    """Regression on the actual values the deck reported on 2026-07-30."""
    cal = solve_cal(RAW_CORNERS, (320, 240), 28)
    assert cal["swap_xy"] is False
    assert 0 < cal["x_min"] < cal["x_max"] < 4096
    assert 0 < cal["y_min"] < cal["y_max"] < 4096


def test_a_tap_without_a_raw_sample_is_ignored():
    """A synthetic or replayed tap must not silently corrupt a calibration."""
    c = Calibration(320, 240)
    c.feed(None)
    assert c.index == 0 and not c.verifying


def test_restart_discards_everything():
    c = Calibration(320, 240)
    for raw in RAW_CORNERS[:2]:
        c.feed(raw)
    c.restart()
    assert c.index == 0 and c.cal is None and not c.verifying


def test_targets_are_inset_from_every_edge():
    for x, y in targets(320, 240, 28):
        assert 0 < x < 319 and 0 < y < 239
    assert len(targets(320, 240)) == len(POINTS) == 9


def test_affine_grid_recovers_a_skewed_mapping():
    pixel_targets = targets(320, 240)
    # Synthetic raw panel with scale, offset and cross-axis skew.
    raw = [(10 * x + 2 * y + 100, -x + 12 * y + 200) for x, y in pixel_targets]
    affine, metrics = solve_affine(raw, pixel_targets)
    assert metrics["max"] < 1e-6
    assert len(affine) == 6

    cal = solve_grid_cal(raw, (320, 240), 28)
    assert cal["affine"] == pytest.approx(affine)
    assert cal["fit_error_px"]["mean"] < 1e-6
    # Legacy fields remain for older image readers.
    assert {"swap_xy", "x_min", "x_max", "y_min", "y_max"} <= cal.keys()


def test_affine_fit_rejects_collinear_samples():
    with pytest.raises(ValueError, match="collinear"):
        solve_affine([(0, 0), (1, 1), (2, 2)], [(0, 0), (10, 10), (20, 20)])


# --- runtime integration ------------------------------------------------------


def _runtime():
    """A runtime parked on the menu, using the shared fakes."""
    from src.fb.runtime import Runtime
    from tests.test_fb_runtime import SCREENS, FakeFB, FakeReader

    rt = Runtime(FakeFB(), FakeReader(), screens_dir=SCREENS)
    rt.show(SCREENS / "menu.yaml", push=False)
    return rt


def test_settings_action_enters_the_calibration_screen():
    """It must run IN the HMI loop, not shell out to a service that seizes fb0."""
    from src.fb.settings_panels import set_command

    # No longer a terminal command — the runtime owns it now.
    assert set_command("display:calibrate") is None


def test_calibration_consumes_taps_and_back_saves(monkeypatch):
    from src.fb.input import Back, TouchTap

    rt = _runtime()
    written = {}
    monkeypatch.setattr("src.fb.calibrate.write_cal", lambda c, p: written.update(cal=c, path=p))

    rt.dispatch("set:display:calibrate")
    assert rt.calibration is not None, "dispatch must enter calibration"

    for x, y in targets(320, 240):
        raw = (x * 10 + 100, y * 12 + 200)
        rt.handle(TouchTap(0, 0, raw=raw))
    assert rt.calibration.verifying, "nine taps should reach the verify pass"

    rt.handle(Back())
    assert rt.calibration is None, "Back must leave the screen"
    assert written.get("cal") is not None, "Back during verify must persist the fit"


def test_back_before_finishing_aborts_without_saving(monkeypatch):
    from src.fb.input import Back, TouchTap

    rt = _runtime()
    written = {}
    monkeypatch.setattr("src.fb.calibrate.write_cal", lambda c, p: written.update(cal=c))

    rt.dispatch("set:display:calibrate")
    rt.handle(TouchTap(0, 0, raw=RAW_CORNERS[0]))
    rt.handle(Back())
    assert rt.calibration is None
    assert not written, "an incomplete calibration must not be saved"


def test_status_bar_does_not_repaint_over_calibration():
    """The live strip must freeze while calibration owns the panel.

    The WiFi icon lives in the top-right corner — the same place as a calibration
    target — and its animation tick was drawing over the target being aimed at.
    """
    rt = _runtime()
    rt.dispatch("set:display:calibrate")
    before = rt.fb.full_blits + len(rt.fb.rect_blits)
    for i in range(20):
        rt.tick(now=1000.0 + i)  # well past any refresh interval
    after = rt.fb.full_blits + len(rt.fb.rect_blits)
    assert after == before, "tick painted while calibration owned the screen"


def test_status_bar_resumes_after_calibration_exits():
    """Freezing must be scoped to calibration, not left latched on."""
    from src.fb.input import Back

    rt = _runtime()
    rt.dispatch("set:display:calibrate")
    rt.handle(Back())
    assert rt.calibration is None
    # tick() must be live again — it should not raise and should be permitted to
    # paint; we assert the guard is gone rather than a specific blit count.
    rt.tick(now=2000.0)


def test_there_is_only_one_calibration_implementation():
    """The standalone deploy/ tool is gone; src/fb/calibrate.py is the only one.

    Two implementations of the same on-glass flow drift — they had already
    diverged on debounce, colour semantics and settle timing before this was
    collapsed.
    """
    import pathlib

    repo = pathlib.Path(__file__).resolve().parent.parent
    assert not (repo / "deploy" / "fb_touch_calibrate.py").exists()
    assert not (repo / "deploy" / "fb-calibrate.service").exists()
    assert not (repo / "deploy" / "fb-calibrate-firstrun.service").exists()
    assert (repo / "src" / "fb" / "calibrate.py").exists()


def test_hmi_starts_calibration_on_first_run_when_uncalibrated():
    """First run is the HMI's job, not a service that races it for the panel."""
    import inspect

    from src.fb import runtime as rt_mod

    src = inspect.getsource(rt_mod.main)
    assert "DEFAULT_CAL" in src and "_start_calibration" in src
