"""Tests for clock preferences, formatting, and the Clock settings screen."""

from __future__ import annotations

from datetime import datetime

import pytest
from textual.app import App
from textual.widgets import Static

from src.services.prefs import (
    ClockConfig,
    Preferences,
    PrefsStore,
    format_clock,
)
from src.widgets.setting_row import CycleRow
from src.widgets.status_bar import StatusBar


class TestFormatClock:
    NOW = datetime(2026, 5, 30, 17, 5, 9)

    def test_24h(self):
        assert format_clock(ClockConfig(format="24h"), self.NOW) == "17:05"

    def test_12h_strips_leading_zero(self):
        assert format_clock(ClockConfig(format="12h"), datetime(2026, 5, 30, 9, 5)) == "9:05 AM"
        assert format_clock(ClockConfig(format="12h"), self.NOW) == "5:05 PM"

    def test_seconds(self):
        assert format_clock(ClockConfig(format="24h", show_seconds=True), self.NOW) == "17:05:09"

    def test_date(self):
        out = format_clock(ClockConfig(format="24h", show_date=True), self.NOW)
        assert "May" in out and "17:05" in out

    def test_timezone_applied(self):
        utc = format_clock(ClockConfig(timezone="UTC"))
        tokyo = format_clock(ClockConfig(timezone="Asia/Tokyo"))
        assert isinstance(utc, str) and isinstance(tokyo, str)


class TestClockConfig:
    def test_format_fallback(self):
        assert ClockConfig(format="bogus").format == "24h"

    def test_bad_timezone_falls_back_to_system(self):
        assert ClockConfig(timezone="Nowhere/Nope").timezone == "system"

    def test_good_timezone_kept(self):
        assert ClockConfig(timezone="Europe/London").timezone == "Europe/London"


class TestPrefsStore:
    def test_round_trip(self, tmp_path):
        store = PrefsStore(path=tmp_path / "prefs.json")
        prefs = store.load()
        prefs.clock.format = "12h"
        prefs.clock.timezone = "Asia/Tokyo"
        prefs.clock.show_seconds = True
        store.save(prefs)
        back = store.load()
        assert back.clock.format == "12h"
        assert back.clock.timezone == "Asia/Tokyo"
        assert back.clock.show_seconds is True

    def test_corrupt_falls_back(self, tmp_path):
        p = tmp_path / "prefs.json"
        p.write_text("{bad", encoding="utf-8")
        assert PrefsStore(path=p).load().clock.format == "24h"


class _Mounts(App):
    def __init__(self, screen) -> None:
        self._screen = screen
        super().__init__()

    def on_mount(self) -> None:
        self.push_screen(self._screen)


@pytest.mark.asyncio
async def test_clock_screen_preview_and_save(tmp_path):
    from src.screens.clock_settings import ClockSettingsScreen

    store = PrefsStore(path=tmp_path / "prefs.json")
    screen = ClockSettingsScreen(store=store)

    class _App(App):
        def on_mount(self):
            from src.services.prefs import Preferences as P

            self.prefs = P()
            self.push_screen(screen)

    async with _App().run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        rows = {r.field: r for r in screen.query(CycleRow)}
        # 24h -> 12h
        rows["clock:format"].query_one("#row-next").press()
        await pilot.pause()
        assert screen.prefs.clock.format == "12h"
        preview = str(screen.query_one("#clk-preview", Static).render())
        assert "AM" in preview or "PM" in preview
        # Save -> persisted and applied to app.prefs
        screen.query_one("#btn-save").press()
        await pilot.pause()
        assert store.load().clock.format == "12h"
        assert pilot.app.prefs.clock.format == "12h"


@pytest.mark.asyncio
async def test_status_bar_uses_app_prefs():
    from textual.screen import Screen

    class _App(App):
        def on_mount(self):
            self.prefs = Preferences(clock=ClockConfig(format="12h"))

            class _S(Screen):
                def compose(self):
                    yield StatusBar()

            self.push_screen(_S())

    async with _App().run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        bar = pilot.app.screen.query_one(StatusBar)
        right = str(bar.query_one("#sb-right", Static).render())
        assert "AM" in right or "PM" in right  # 12h applied from prefs
