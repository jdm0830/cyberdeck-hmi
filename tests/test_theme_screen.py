"""Theme screen + theme_prefs store tests."""

from __future__ import annotations

import pytest
from textual.app import App

from src.models import ThemeConfig
from src.screens.theme_screen import ThemeScreen
from src.services.theme_prefs import (
    DEFAULT_PALETTE,
    PALETTES,
    ThemeChoice,
    ThemeStore,
    apply_choice,
    apply_night,
    apply_palette,
)
from src.widgets.setting_row import CycleRow

# --------------------------------------------------------------------------- #
# store / pure helpers
# --------------------------------------------------------------------------- #


def test_store_round_trip(tmp_path):
    store = ThemeStore(path=tmp_path / "theme.json")
    assert store.load().palette == DEFAULT_PALETTE  # default when missing

    store.save(ThemeChoice(palette="Matrix Green", night_mode=True))
    loaded = store.load()
    assert loaded.palette == "Matrix Green"
    assert loaded.night_mode is True


def test_store_rejects_unknown_palette(tmp_path):
    store = ThemeStore(path=tmp_path / "theme.json")
    (tmp_path / "theme.json").write_text('{"palette": "Nope", "night_mode": false}')
    assert store.load().palette == DEFAULT_PALETTE


def test_store_handles_garbage(tmp_path):
    p = tmp_path / "theme.json"
    p.write_text("{not json")
    assert ThemeStore(path=p).load().palette == DEFAULT_PALETTE


def test_apply_palette_mutates_theme():
    theme = ThemeConfig()
    assert apply_palette(theme, "Amber Mono") is True
    assert theme.primary == PALETTES["Amber Mono"]["primary"]
    assert apply_palette(theme, "Unknown") is False


def test_apply_night_swaps_primary_secondary():
    theme = ThemeConfig()
    p, s = theme.primary, theme.secondary
    apply_night(theme)
    assert theme.primary == s
    assert theme.secondary == p


def test_apply_choice_palette_then_night():
    theme = ThemeConfig()
    apply_choice(theme, ThemeChoice(palette="Matrix Green", night_mode=True))
    base = PALETTES["Matrix Green"]
    # night swaps the just-applied palette's primary/secondary
    assert theme.primary == base["secondary"]
    assert theme.secondary == base["primary"]


# --------------------------------------------------------------------------- #
# screen mount + live apply
# --------------------------------------------------------------------------- #


class _Mounts(App):
    def __init__(self, screen) -> None:
        self._screen = screen
        self.cfg = type("Cfg", (), {"theme": ThemeConfig()})()
        self.applied = 0
        super().__init__()

    def _apply_theme(self) -> None:
        self.applied += 1

    def on_mount(self) -> None:
        self.push_screen(self._screen)


@pytest.mark.asyncio
async def test_theme_screen_cycles_and_applies(tmp_path):
    screen = ThemeScreen(store=ThemeStore(path=tmp_path / "theme.json"))
    async with _Mounts(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        app = pilot.app
        before = app.applied
        before_primary = app.cfg.theme.primary

        palette_row = screen.query(CycleRow).first()
        palette_row.query_one("#row-next").press()  # cycle palette
        await pilot.pause()

        assert app.applied > before  # _apply_theme was invoked
        assert app.cfg.theme.primary != before_primary  # theme actually changed


@pytest.mark.asyncio
async def test_theme_screen_save_persists(tmp_path):
    path = tmp_path / "theme.json"
    screen = ThemeScreen(store=ThemeStore(path=path))
    async with _Mounts(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        screen.query(CycleRow).first().query_one("#row-next").press()
        await pilot.pause()
        from textual.widgets import Button

        screen.query_one("#btn-save", Button).press()
        await pilot.pause()

    assert path.exists()
    assert ThemeStore(path=path).load().palette in PALETTES
