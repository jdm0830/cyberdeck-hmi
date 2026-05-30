"""Integration tests for screen transitions and navigation (TEST-01, GAP-1).

These exercise the Textual reactive lifecycle (``push_screen``/``dismiss``,
reactive watchers, DOM queries) inside a running app via ``run_test()`` — the
most fragile part of the codebase and the bit smoke tests cannot cover.
"""

from __future__ import annotations

import pytest
from textual.app import App
from textual.widgets import Button

from src.models import Config
from src.screens.confirm import ConfirmScreen
from src.screens.menu import MenuScreen
from src.widgets.menu_button import Breadcrumb


def _menu_config() -> Config:
    return Config.model_validate(
        {
            "meta": {"name": "TestDeck"},
            "menu": {
                "style": "grid",
                "columns": 2,
                "items": [
                    {
                        "id": "tools",
                        "label": "Tools",
                        "type": "submenu",
                        "items": [
                            {
                                "id": "child",
                                "label": "Child Tool",
                                "type": "command",
                                "exec": "echo hi",
                            },
                        ],
                    },
                    {"id": "off", "label": "Power Off", "type": "command", "exec": "true"},
                ],
            },
        }
    )


class _ScreenHarness(App):
    """Minimal app that mounts a single screen for isolated testing."""

    def __init__(self, screen) -> None:
        self._screen = screen
        super().__init__()

    def on_mount(self) -> None:
        self.push_screen(self._screen)


@pytest.mark.asyncio
async def test_menu_submenu_navigation_and_back():
    screen = MenuScreen(config=_menu_config())
    app = _ScreenHarness(screen)
    async with app.run_test() as pilot:
        await pilot.pause()
        # Root level: back disabled, two root buttons, breadcrumb is "Home".
        assert screen.query_one("#btn-back", Button).disabled is True
        assert screen.query_one("#menu-btn-tools") is not None
        assert screen.query_one("#breadcrumb-bar", Breadcrumb).text == "Home"

        # Navigate into the submenu.
        await pilot.click("#menu-btn-tools")
        await pilot.pause()
        assert len(screen.path) == 1
        assert screen.query_one("#menu-btn-child") is not None
        # BUG-02 regression: in-place mutation would leave the watcher unfired.
        assert screen.query_one("#btn-back", Button).disabled is False
        assert "Tools" in screen.query_one("#breadcrumb-bar", Breadcrumb).text

        # Navigate back to root.
        await pilot.click("#btn-back")
        await pilot.pause()
        assert len(screen.path) == 0
        assert screen.query_one("#btn-back", Button).disabled is True
        assert screen.query_one("#breadcrumb-bar", Breadcrumb).text == "Home"


@pytest.mark.asyncio
async def test_confirm_screen_returns_bool():
    results: list[bool] = []
    app = _ScreenHarness(MenuScreen(config=_menu_config()))
    async with app.run_test() as pilot:
        await pilot.pause()
        app.push_screen(ConfirmScreen(title="Reboot?", message="Sure?"), callback=results.append)
        await pilot.pause()
        assert isinstance(app.screen, ConfirmScreen)
        # Focus defaults to Cancel; click OK explicitly.
        await pilot.click("#btn-ok")
        await pilot.pause()
        assert results == [True]


@pytest.mark.asyncio
async def test_confirm_cancel_returns_false():
    results: list[bool] = []
    app = _ScreenHarness(MenuScreen(config=_menu_config()))
    async with app.run_test() as pilot:
        await pilot.pause()
        app.push_screen(ConfirmScreen(), callback=results.append)
        await pilot.pause()
        await pilot.click("#btn-cancel")
        await pilot.pause()
        assert results == [False]
