# Tests — fb HMI screensaver: rain renderer, Jack mask, idle controller

from __future__ import annotations

import random
from pathlib import Path

import pytest
from PIL import Image

from src.fb import screensaver as ss
from src.services.prefs import ScreensaverConfig

SIZE = (320, 240)


class FakeFB:
    width, height = SIZE

    def __init__(self) -> None:
        self.frames = 0
        self.unblanks = 0

    def blit_full(self, data: bytes) -> None:
        self.frames += 1

    def unblank(self) -> None:
        self.unblanks += 1


class FakeBacklight:
    def __init__(self, pct: int = 80, *, writable: bool = True) -> None:
        self.pct = pct
        self._writable = writable

    def percent(self) -> int:
        return self.pct

    def set_percent(self, pct: int) -> None:
        if not self._writable:
            raise OSError("read-only backlight")
        self.pct = pct


# ── rain renderer ────────────────────────────────────────────────────────────


def test_step_returns_a_full_panel_frame() -> None:
    field = ss.RainField(*SIZE, rng=random.Random(1))
    frame = field.step()
    assert frame.size == SIZE
    assert frame.mode == "RGB"


def test_rain_is_deterministic_for_a_seed() -> None:
    """Same seed, same frames — so a preview render is reproducible."""
    a = ss.RainField(*SIZE, rng=random.Random(7))
    b = ss.RainField(*SIZE, rng=random.Random(7))
    for _ in range(5):
        assert a.step().tobytes() == b.step().tobytes()


def test_rain_actually_moves() -> None:
    field = ss.RainField(*SIZE, rng=random.Random(3))
    first = field.step().tobytes()
    for _ in range(4):
        later = field.step().tobytes()
    assert later != first


def test_columns_respawn_after_falling_off() -> None:
    """A column that runs past the bottom restarts above the top, not forever."""
    field = ss.RainField(*SIZE, rng=random.Random(5))
    for _ in range(400):
        field.step()
    assert all(-field.rows <= h <= field.rows * 2 for h in field.heads)


def test_mask_blacks_out_everything_outside_it() -> None:
    mask = Image.new("L", SIZE, 0)
    mask.paste(255, (100, 100, 140, 140))  # one small window of rain
    field = ss.RainField(*SIZE, mask=mask, rng=random.Random(11))
    for _ in range(10):
        frame = field.step()
    assert frame.getpixel((10, 10)) == (0, 0, 0)  # outside the mask
    inside = [frame.getpixel((x, y)) for x in range(100, 140) for y in range(100, 140)]
    assert any(px != (0, 0, 0) for px in inside)  # the window has rain in it


def test_green_fades_with_distance_from_the_head() -> None:
    head, mid, tail = ss.green(0), ss.green(4), ss.green(20)
    assert head[1] >= mid[1] > tail[1]  # green channel dims down the trail


def test_charset_and_font_agree() -> None:
    font, charset = ss.rain_font()
    assert charset and all(len(c) == 1 for c in charset)
    assert font.getlength(charset[0]) > 0


# ── Jack mask ────────────────────────────────────────────────────────────────


def test_procedural_mask_has_rain_and_cutouts() -> None:
    mask = ss.make_jack_mask(*SIZE)
    lo, hi = mask.getextrema()
    assert (lo, hi) == (0, 255)  # both silhouette and background present
    assert mask.getpixel((160, 130)) == 255  # face centre shows rain


def test_missing_asset_falls_back_to_the_procedural_skull(tmp_path: Path) -> None:
    mask = ss.load_jack_mask(*SIZE, tmp_path)  # empty dir — no jack.png
    assert mask.size == SIZE
    assert mask.getextrema() == (0, 255)


def test_transparent_cutout_asset_is_inverted(tmp_path: Path) -> None:
    """A black plate with a transparent hole: the hole is where rain shows."""
    art = Image.new("RGBA", (64, 64), (0, 0, 0, 255))
    art.paste((0, 0, 0, 0), (16, 16, 48, 48))  # transparent window
    art.save(tmp_path / "jack.png")
    mask = ss.load_jack_mask(*SIZE, tmp_path)
    assert mask.getpixel((160, 120)) == 255  # the hole -> rain
    assert mask.getpixel((5, 5)) == 0  # the opaque plate -> black


def test_bright_on_black_asset_is_used_as_is(tmp_path: Path) -> None:
    art = Image.new("RGB", (64, 64), (0, 0, 0))
    art.paste((255, 255, 255), (16, 16, 48, 48))  # bright skull on black
    art.save(tmp_path / "jack.png")
    mask = ss.load_jack_mask(*SIZE, tmp_path)
    assert mask.getpixel((160, 120)) == 255
    assert mask.getpixel((5, 5)) == 0


# ── controller ───────────────────────────────────────────────────────────────


def _saver(cfg: ScreensaverConfig | None = None, **kwargs) -> tuple[ss.Screensaver, FakeFB]:
    fb = FakeFB()
    saver = ss.Screensaver(fb, cfg or ScreensaverConfig(), rng=random.Random(2), **kwargs)
    return saver, fb


def test_start_paints_and_dims() -> None:
    backlight = FakeBacklight(80)
    saver, fb = _saver(ScreensaverConfig(dim_percent=5), backlight=backlight)
    saver.start(100.0)
    assert saver.active and fb.frames == 1
    assert backlight.pct == 5


def test_stop_restores_the_brightness() -> None:
    backlight = FakeBacklight(70)
    saver, _ = _saver(backlight=backlight)
    saver.start(0.0)
    saver.stop()
    assert not saver.active and backlight.pct == 70


def test_frames_are_capped_at_the_frame_rate() -> None:
    saver, fb = _saver()
    saver.start(0.0)  # frame 1
    saver.tick(0.0)  # same instant — not due
    saver.tick(0.001)
    assert fb.frames == 1
    saver.tick(1.0 / ss.FPS)  # now due
    assert fb.frames == 2


def test_tick_keeps_the_panel_unblanked() -> None:
    saver, fb = _saver()
    saver.start(0.0)
    assert fb.unblanks == 1
    saver.tick(ss.UNBLANK_INTERVAL / 2)
    assert fb.unblanks == 1  # throttled
    saver.tick(ss.UNBLANK_INTERVAL)
    assert fb.unblanks == 2


def test_disabled_saver_never_starts() -> None:
    saver, fb = _saver(ScreensaverConfig(mode="off"))
    assert not saver.enabled
    saver.start(0.0)
    assert not saver.active and fb.frames == 0


def test_start_is_idempotent() -> None:
    saver, fb = _saver()
    saver.start(0.0)
    saver.start(0.0)
    assert fb.frames == 1


def test_tick_and_stop_before_start_do_nothing() -> None:
    saver, fb = _saver()
    saver.tick(5.0)
    saver.stop()
    assert fb.frames == 0 and not saver.active


def test_readonly_backlight_does_not_break_the_saver() -> None:
    saver, fb = _saver(backlight=FakeBacklight(60, writable=False))
    saver.start(0.0)
    assert saver.active and fb.frames == 1
    saver.stop()  # must not raise on restore either
    assert not saver.active


def test_skull_mode_masks_the_rain(tmp_path: Path) -> None:
    saver, _ = _saver(ScreensaverConfig(mode="skull"), assets_dir=tmp_path)
    saver.start(0.0)
    assert saver.field is not None and saver.field.mask is not None


def test_matrix_mode_is_unmasked() -> None:
    saver, _ = _saver(ScreensaverConfig(mode="matrix"))
    saver.start(0.0)
    assert saver.field is not None and saver.field.mask is None


def test_idle_seconds_comes_from_the_config() -> None:
    saver, _ = _saver(ScreensaverConfig(idle_seconds=45))
    assert saver.idle_seconds == 45.0


# ── boot splash ──────────────────────────────────────────────────────────────


class Clock:
    """Monotonic time that only moves when the splash waits out a frame.

    Kept in whole microseconds so that waiting ten 0.1s frames lands on exactly
    1.0s. A plain float sum gives 0.9999999999999999 and buys the splash a
    phantom eleventh frame — drift belonging to the fake, not to the real
    ``time.monotonic()``, which never accumulates a period at all.
    """

    def __init__(self) -> None:
        self.us = 0

    def __call__(self) -> float:
        return self.us / 1e6

    def wait(self, seconds: float) -> None:
        self.us += round(seconds * 1e6)


class FakeSplashReader:
    """Stays quiet for *quiet_polls* polls, then reports an event.

    ``blocking`` is the interesting knob. A real
    :meth:`~src.fb.input.InputReader.poll` waits out its timeout — modelled by
    advancing the clock — but only while it has a device registered; with none it
    returns instantly, and then nothing but the splash's own sleep is pacing a
    full-frame blit loop.
    """

    def __init__(
        self, clock: Clock, quiet_polls: int | None = None, *, blocking: bool = True
    ) -> None:
        self.clock = clock
        self.quiet_polls = quiet_polls
        self.blocking = blocking
        self.polls = 0
        self.timeouts: list[float | None] = []

    def poll(self, timeout: float | None = None) -> list:
        self.polls += 1
        self.timeouts.append(timeout)
        if self.blocking:
            self.clock.wait(timeout or 0.0)
        if self.quiet_polls is not None and self.polls > self.quiet_polls:
            return ["a key the user pressed"]
        return []


def _splash(
    cfg,
    *,
    quiet_polls: int | None = None,
    reader: bool = False,
    blocking: bool = True,
    **kwargs,
) -> tuple[bool, FakeFB, FakeSplashReader | None]:
    """Run the splash against a fake panel and a virtual clock."""
    fb = FakeFB()
    clock = Clock()
    want_reader = reader or quiet_polls is not None or not blocking
    rdr = FakeSplashReader(clock, quiet_polls, blocking=blocking) if want_reader else None
    done = ss.play_boot_splash(
        fb,
        cfg,
        reader=rdr,
        time_fn=clock,
        sleep_fn=clock.wait,
        rng=random.Random(4),
        **kwargs,
    )
    return done, fb, rdr


def test_splash_paints_for_its_configured_duration() -> None:
    from src.services.prefs import BootSplashConfig

    done, fb, _ = _splash(BootSplashConfig(mode="matrix", seconds=1.0))
    assert done
    assert fb.frames == int(ss.FPS)  # duration × frame rate, not a frame count
    assert fb.unblanks == fb.frames  # the panel must not blank mid-splash


def test_any_input_skips_the_splash() -> None:
    """Nobody wants to sit through an animation twice."""
    from src.services.prefs import BootSplashConfig

    done, fb, reader = _splash(BootSplashConfig(mode="matrix", seconds=5.0), quiet_polls=2)
    assert not done
    assert fb.frames == 3  # two quiet frames, then the one that saw the press
    assert reader is not None
    assert reader.timeouts == [1.0 / ss.FPS] * 3  # the poll timeout paces the frames


def test_a_quiet_reader_does_not_cut_the_splash_short() -> None:
    from src.services.prefs import BootSplashConfig

    done, fb, _ = _splash(BootSplashConfig(mode="matrix", seconds=1.0), reader=True)
    assert done and fb.frames == int(ss.FPS)


def test_a_reader_that_never_blocks_still_gets_paced() -> None:
    """`poll` returns instantly with no device registered — plausible at boot,
    since deck-input.service starts late. An unpaced full-frame loop is the fbtft
    SPI flood that hard-hangs this kernel, so the splash must do its own waiting.
    """
    from src.services.prefs import BootSplashConfig

    done, fb, reader = _splash(BootSplashConfig(mode="matrix", seconds=1.0), blocking=False)
    assert done
    assert fb.frames == int(ss.FPS)  # ten frames in a second, not ten thousand
    assert reader is not None and reader.polls == fb.frames


def test_splash_off_paints_nothing() -> None:
    from src.services.prefs import BootSplashConfig

    done, fb, _ = _splash(BootSplashConfig(mode="off"))
    assert not done and fb.frames == 0


def test_zero_seconds_paints_nothing() -> None:
    """`seconds` reaching 0 must disable it, not paint one stray frame."""
    from src.services.prefs import BootSplashConfig

    done, fb, _ = _splash(BootSplashConfig(mode="skull", seconds=0.0))
    assert not done and fb.frames == 0


def test_skull_splash_masks_the_rain(tmp_path: Path) -> None:
    from src.services.prefs import BootSplashConfig

    done, fb, _ = _splash(BootSplashConfig(mode="skull", seconds=0.5), assets_dir=tmp_path)
    assert done and fb.frames == int(ss.FPS * 0.5)


def test_splash_opens_mid_storm() -> None:
    """A cold field is empty for longer than a 2s splash lasts."""
    cold = ss.RainField(*SIZE, rng=random.Random(4))
    assert all(h <= 0 for h in cold.heads)  # every column still above the panel

    warm = ss.RainField(*SIZE, rng=random.Random(4), warm=True)
    assert any(h > 0 for h in warm.heads)  # rain already on the panel
    assert warm.step().getcolors() != cold.step().getcolors()


def test_the_splash_field_is_the_warm_one() -> None:
    """Wired end to end — the flag is useless if the splash doesn't pass it."""
    from src.services.prefs import BootSplashConfig

    seen: list[bool] = []
    real = ss._rain_for

    def spy(*args, **kwargs):
        seen.append(kwargs.get("warm", False))
        return real(*args, **kwargs)

    ss._rain_for = spy
    try:
        _splash(BootSplashConfig(mode="matrix", seconds=0.2))
    finally:
        ss._rain_for = real
    assert seen == [True]


def test_assets_default_to_the_repo_not_the_cwd() -> None:
    """A service's WorkingDirectory must not decide whether Jack renders."""
    assert (ss.ASSETS_DIR / "jack.png").exists()


def test_to_rgb565_is_two_bytes_per_pixel() -> None:
    data = ss.to_rgb565(Image.new("RGB", (4, 2), (255, 0, 0)))
    assert len(data) == 4 * 2 * 2
    assert data[:2] == (0xF800).to_bytes(2, "little")  # pure red in RGB565


@pytest.mark.parametrize("mode", ["matrix", "skull", "off"])
def test_every_configured_mode_is_constructible(mode: str, tmp_path: Path) -> None:
    saver, _ = _saver(ScreensaverConfig(mode=mode), assets_dir=tmp_path)
    saver.start(0.0)
    saver.tick(1.0)
    saver.stop()
