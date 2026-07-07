"""End-to-end copy/paste/menu flow driven through the real CyberDeckApp."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from textual.screen import Screen
from textual.widgets import Button, Input

from src.app import _LONG_PRESS_S, CyberDeckApp
from src.screens.clipboard_history import ClipboardHistoryScreen
from src.screens.clipboard_menu import ClipboardMenu

_CONFIG = """
meta:
  name: "Clip"
boot:
  splash:
    duration_ms: 50
login:
  enabled: false
menu:
  items:
    - {id: hello, label: "Hello", type: command, exec: "echo hi"}
"""


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    monkeypatch.setenv("CYBERDECK_CLIPBOARD", str(tmp_path / "clipboard.json"))
    path = tmp_path / "cyberdeck.yaml"
    path.write_text(_CONFIG, encoding="utf-8")
    return str(path)


class _InputScreen(Screen):
    def compose(self):
        yield Input(id="field")


async def _to_menu(pilot):
    await pilot.pause()
    await pilot.press("space")  # skip splash
    await pilot.pause()


async def _focus_field(app, pilot):
    app.push_screen(_InputScreen())
    await pilot.pause()
    field = app.screen.query_one("#field", Input)
    field.focus()
    await pilot.pause()
    return field


@pytest.mark.asyncio
async def test_action_copy_records_entry(isolated):
    app = CyberDeckApp(config_path=isolated, windowed=True)
    async with app.run_test() as pilot:
        await _to_menu(pilot)
        app.action_copy("10.0.0.9", "ipv4")
        await pilot.pause()
        assert app.deck_clipboard.current.value == "10.0.0.9"
        assert app.deck_clipboard.current.kind == "ipv4"


@pytest.mark.asyncio
async def test_right_click_opens_menu(isolated):
    app = CyberDeckApp(config_path=isolated, windowed=True)
    async with app.run_test() as pilot:
        await _to_menu(pilot)
        app.action_copy("1.2.3.4", "ipv4")
        app._open_clipboard_menu()
        await pilot.pause()
        assert isinstance(app.screen, ClipboardMenu)


@pytest.mark.asyncio
async def test_right_button_mouse_down_opens_menu(isolated):
    # The touch daemon's long-press arrives as a button-3 (right) MouseDown; the
    # app's on_mouse_down must route that to the paste menu.
    app = CyberDeckApp(config_path=isolated, windowed=True)
    async with app.run_test() as pilot:
        await _to_menu(pilot)
        app.on_mouse_down(SimpleNamespace(button=3, screen_x=5, screen_y=5))
        await pilot.pause()
        assert isinstance(app.screen, ClipboardMenu)


@pytest.mark.asyncio
async def test_left_button_hold_opens_menu(isolated):
    # With a real mouse/emulator (down+up arrive with real timing) a press-and-
    # hold on the left button opens the same paste menu the daemon's right-click does.
    app = CyberDeckApp(config_path=isolated, windowed=True)
    async with app.run_test(size=(60, 20)) as pilot:
        await _to_menu(pilot)
        await pilot.mouse_down(offset=(10, 8))
        await pilot.pause(_LONG_PRESS_S + 0.25)
        assert isinstance(app.screen, ClipboardMenu)
        await pilot.mouse_up()


@pytest.mark.asyncio
async def test_quick_tap_does_not_open_menu(isolated):
    app = CyberDeckApp(config_path=isolated, windowed=True)
    async with app.run_test(size=(60, 20)) as pilot:
        await _to_menu(pilot)
        await pilot.mouse_down(offset=(10, 8))
        await pilot.mouse_up(offset=(10, 8))
        await pilot.pause(_LONG_PRESS_S + 0.25)
        assert not isinstance(app.screen, ClipboardMenu)


@pytest.mark.asyncio
async def test_drag_cancels_hold(isolated):
    # A held drag (swipe/scroll) must not become a long-press.
    app = CyberDeckApp(config_path=isolated, windowed=True)
    async with app.run_test(size=(60, 20)) as pilot:
        await _to_menu(pilot)
        app.on_mouse_down(SimpleNamespace(button=1, screen_x=10, screen_y=8))
        assert app._hold_timer is not None
        app.on_mouse_move(SimpleNamespace(screen_x=10, screen_y=12))  # moved 4 cells
        assert app._hold_timer is None
        await pilot.pause(_LONG_PRESS_S + 0.2)
        assert not isinstance(app.screen, ClipboardMenu)


@pytest.mark.asyncio
async def test_paste_inserts_into_focused_input(isolated):
    app = CyberDeckApp(config_path=isolated, windowed=True)
    async with app.run_test() as pilot:
        await _to_menu(pilot)
        field = await _focus_field(app, pilot)
        app.paste_value("pasted-text")
        await pilot.pause()
        assert field.value == "pasted-text"


@pytest.mark.asyncio
async def test_menu_paste_button_inserts_current(isolated):
    app = CyberDeckApp(config_path=isolated, windowed=True)
    async with app.run_test() as pilot:
        await _to_menu(pilot)
        field = await _focus_field(app, pilot)
        app.action_copy("copied-val", "text")
        app._open_clipboard_menu()
        await pilot.pause()
        menu = app.screen
        assert isinstance(menu, ClipboardMenu)
        menu.query_one("#btn-paste", Button).press()
        await pilot.pause()
        assert field.value == "copied-val"
        assert not isinstance(app.screen, ClipboardMenu)  # menu dismissed


@pytest.mark.asyncio
async def test_menu_history_more_opens_full_screen(isolated):
    app = CyberDeckApp(config_path=isolated, windowed=True)
    async with app.run_test() as pilot:
        await _to_menu(pilot)
        app.action_copy("8.8.8.8", "ipv4")
        app._open_clipboard_menu()
        await pilot.pause()
        menu = app.screen
        menu.query_one("#btn-history", Button).press()
        await pilot.pause()
        menu.query_one("#btn-more", Button).press()
        await pilot.pause()
        await pilot.pause()
        assert isinstance(app.screen, ClipboardHistoryScreen)


@pytest.mark.asyncio
async def test_status_bar_opens_history(isolated):
    app = CyberDeckApp(config_path=isolated, windowed=True)
    async with app.run_test() as pilot:
        await _to_menu(pilot)
        app.action_copy("host.example.com")
        app.action_open("clipboard")
        await pilot.pause()
        assert isinstance(app.screen, ClipboardHistoryScreen)
        body = str(app.screen.query_one("#clip-body").render())
        assert "host.example.com" in body
