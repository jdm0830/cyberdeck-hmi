"""Tests for the screensaver screen and the idle-watcher service."""

from __future__ import annotations

import random

import pytest
from textual.app import App

from src.screens.screensaver import (
    MatrixRain,
    ScreenSaverScreen,
    SkullPulse,
    load_skull,
)
from src.services.idle_watcher import IdleWatcher

# --------------------------------------------------------------------------- #
# screen mount + dismissal
# --------------------------------------------------------------------------- #


class _Host(App):
    """Minimal host that pushes the target screen over the default screen.

    The default screen acts as the base the screensaver pops back to.
    """

    def __init__(self, screen) -> None:
        self._target = screen
        super().__init__()

    def on_mount(self) -> None:
        self.push_screen(self._target)

    def get_default_screen(self):
        from textual.screen import Screen

        return Screen()


@pytest.mark.asyncio
async def test_matrix_screensaver_mounts_and_animates():
    screen = ScreenSaverScreen(mode="matrix", rng=random.Random(1))
    async with _Host(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        rain = screen.query_one(MatrixRain)
        rain.step(60, 20)  # force a frame regardless of layout timing
        await pilot.pause()
        assert rain._cols == 60
        assert rain._rows == 20


@pytest.mark.asyncio
async def test_any_key_dismisses_screensaver():
    screen = ScreenSaverScreen(mode="matrix", rng=random.Random(2))
    app = _Host(screen)
    async with app.run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        assert isinstance(app.screen, ScreenSaverScreen)
        await pilot.press("a")  # ANY key dismisses
        await pilot.pause()
        assert not isinstance(app.screen, ScreenSaverScreen)


@pytest.mark.asyncio
async def test_skull_mode_falls_back_when_missing(monkeypatch):
    # When the asset is missing, skull mode degrades to matrix (never crashes).
    monkeypatch.setattr("src.screens.screensaver.load_skull", lambda: None)
    screen = ScreenSaverScreen(mode="skull")
    assert screen.mode == "matrix"


@pytest.mark.asyncio
async def test_skull_mode_mounts_when_asset_present():
    if load_skull() is None:
        pytest.skip("skull asset not present in this checkout")
    screen = ScreenSaverScreen(mode="skull")
    assert screen.mode == "skull"
    async with _Host(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        skull = screen.query_one(SkullPulse)
        skull.step()
        await pilot.pause()


# --------------------------------------------------------------------------- #
# idle watcher service (pure unit tests)
# --------------------------------------------------------------------------- #


class _FakeTimer:
    def __init__(self) -> None:
        self.stopped = False

    def stop(self) -> None:
        self.stopped = True


class _FakeApp:
    def __init__(self) -> None:
        self.pushed: list[str] = []
        self.timer = _FakeTimer()

    def set_interval(self, interval, callback):
        return self.timer

    def push_screen(self, name):
        self.pushed.append(name)


class _FakeBacklight:
    def __init__(self, pct: int = 80) -> None:
        self._pct = pct

    def percent(self) -> int:
        return self._pct

    def set_percent(self, pct: int) -> None:
        self._pct = pct


def test_idle_watcher_trips_after_idle():
    app = _FakeApp()
    bl = _FakeBacklight(80)
    w = IdleWatcher(app, idle_seconds=10, backlight=bl, dim_percent=5)
    w.start()
    assert app.pushed == []
    # Simulate elapsed idle time by rewinding the last-active marker.
    w._last_active -= 11
    assert w.should_trip()
    w.tick()
    assert app.pushed == ["screensaver"]
    assert bl.percent() == 5  # dimmed on trip


def test_idle_watcher_poke_resets_and_restores():
    app = _FakeApp()
    bl = _FakeBacklight(80)
    w = IdleWatcher(app, idle_seconds=10, backlight=bl, dim_percent=5)
    w.start()
    w._last_active -= 11
    w.tick()  # trips + dims to 5
    assert bl.percent() == 5
    w.poke()  # activity resumes -> restore brightness
    assert bl.percent() == 80
    assert w.idle_for() < 1.0


def test_idle_watcher_no_backlight_is_safe():
    app = _FakeApp()
    w = IdleWatcher(app, idle_seconds=10, backlight=None)
    w.start()
    w._last_active -= 11
    w.tick()
    assert app.pushed == ["screensaver"]  # works without a backlight
    w.poke()  # no crash without a backlight


def test_idle_watcher_does_not_double_trip():
    app = _FakeApp()
    w = IdleWatcher(app, idle_seconds=10, backlight=None)
    w.start()
    w._last_active -= 11
    w.tick()
    w._last_active -= 11
    w.tick()  # already active -> should not push again
    assert app.pushed == ["screensaver"]


def test_idle_watcher_stop():
    app = _FakeApp()
    w = IdleWatcher(app, idle_seconds=10)
    w.start()
    w.stop()
    assert app.timer.stopped
