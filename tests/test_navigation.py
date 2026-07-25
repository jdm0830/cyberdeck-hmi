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


@pytest.mark.asyncio
async def test_missing_tool_offers_install():
    """Tapping a not-installed Explore tool offers to install it, not launch it."""
    cfg = Config.model_validate(
        {
            "meta": {"name": "T"},
            "menu": {
                "columns": 2,
                "items": [
                    {
                        "id": "ghost",
                        "label": "Ghost",
                        "type": "command",
                        "exec": "not_a_real_cmd_zzz_987",
                    },
                ],
            },
        }
    )
    screen = MenuScreen(config=cfg)
    async with _ScreenHarness(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        btn = screen.query_one("#menu-btn-ghost", Button)
        assert btn.disabled is False  # tappable despite being uninstalled
        assert "·get" in str(btn.label)
        btn.press()
        await pilot.pause()
        # An install-offer ConfirmScreen is now on top.
        assert isinstance(pilot.app.screen, ConfirmScreen)
        assert "Install" in str(pilot.app.screen.query_one("#confirm-title").render())


@pytest.mark.asyncio
async def test_section_get_all_button_visibility_and_offer():
    """'Get all (N)' appears only on a level with missing tools and offers install."""
    cfg = Config.model_validate(
        {
            "meta": {"name": "T"},
            "menu": {
                "columns": 2,
                "items": [
                    {
                        "id": "cat",
                        "label": "Cat",
                        "type": "submenu",
                        "items": [
                            {
                                "id": "g1",
                                "label": "G1",
                                "type": "command",
                                "exec": "not_real_cmd_1",
                            },
                            {
                                "id": "g2",
                                "label": "G2",
                                "type": "command",
                                "exec": "not_real_cmd_2",
                            },
                        ],
                    },
                ],
            },
        }
    )
    screen = MenuScreen(config=cfg)
    async with _ScreenHarness(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        sect = screen.query_one("#btn-get-section", Button)
        assert sect.display is False  # root: only a submenu, no tools
        screen.query_one("#menu-btn-cat", Button).press()
        await pilot.pause()
        assert sect.display is True
        assert "Get all (2)" in str(sect.label)
        sect.press()
        await pilot.pause()
        assert isinstance(pilot.app.screen, ConfirmScreen)


@pytest.mark.asyncio
async def test_install_all_action_offers_confirm(monkeypatch):
    """The Settings 'Install All Tools' action gathers the toolkit and confirms."""
    from src.services import tool_catalog

    monkeypatch.setattr(tool_catalog, "resolve_exec_path", lambda _exe: None)
    cfg = Config.model_validate(
        {
            "meta": {"name": "T"},
            "menu": {
                "columns": 2,
                "items": [
                    {
                        "id": "ia",
                        "label": "Install All Tools",
                        "type": "internal",
                        "action": "install_all",
                    },
                ],
            },
        }
    )
    screen = MenuScreen(config=cfg)
    async with _ScreenHarness(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        screen.query_one("#menu-btn-ia", Button).press()
        await pilot.pause()
        assert isinstance(pilot.app.screen, ConfirmScreen)
