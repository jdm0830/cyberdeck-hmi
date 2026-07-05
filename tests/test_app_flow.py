"""End-to-end app flow tests: loader transition and login routing.

Covers DESIGN-07 (login.enabled:false must skip straight to the menu) and the
PIN auth -> menu path. Replaces the ad-hoc root-level e2e_test.py (BUG-10,
CONFIG-03) with a pytest-discoverable async test using public APIs.
"""

from __future__ import annotations

import pytest
from textual.app import App
from textual.widgets import Button, Static

from src.app import CyberDeckApp
from src.screens.login import LoginScreen
from src.screens.menu import MenuScreen
from src.widgets.menu_grid import MenuGrid
from src.widgets.onscreen_keyboard import OnScreenKeyboard

_FLEX_CONFIG = """
meta:
  name: "Flex"
boot:
  splash:
    duration_ms: 50
login:
  enabled: false
menu:
  columns: 2
  items:
    - {id: a, label: "A", type: command, exec: "echo a"}
    - {id: b, label: "B", type: command, exec: "echo b"}
    - {id: c, label: "C", type: command, exec: "echo c"}
    - {id: d, label: "D", type: command, exec: "echo d"}
    - {id: e, label: "E", type: command, exec: "echo e"}
    - {id: f, label: "F", type: command, exec: "echo f"}
"""


async def _menu_at(config_path, size):
    """Run to the menu at a given terminal size; yield the menu screen."""
    app = CyberDeckApp(config_path=config_path, windowed=True)
    async with app.run_test(size=size) as pilot:
        await pilot.pause()
        await pilot.press("space")
        await pilot.pause()
        assert isinstance(app.screen, MenuScreen)
        yield app.screen


@pytest.mark.asyncio
async def test_menu_is_compact_on_a_small_panel(isolated_home):
    """A tiny SPI-sized panel stays compact: -compact class, configured columns."""
    config_path = _write_config(isolated_home, _FLEX_CONFIG)
    async for screen in _menu_at(config_path, (60, 20)):
        assert screen.has_class("-compact")
        assert screen.query_one("#menu-grid", MenuGrid).columns == 2


@pytest.mark.asyncio
async def test_menu_flexes_wider_on_a_roomy_display(isolated_home):
    """A large display drops -compact and widens the grid beyond the base columns."""
    config_path = _write_config(isolated_home, _FLEX_CONFIG)
    async for screen in _menu_at(config_path, (160, 50)):
        assert not screen.has_class("-compact")
        assert screen.query_one("#menu-grid", MenuGrid).columns > 2


@pytest.fixture
def isolated_home(tmp_path, monkeypatch):
    """Point config/auth storage at a temp dir so tests never touch real $HOME."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    return tmp_path


def _write_config(tmp_path, text: str) -> str:
    path = tmp_path / "cyberdeck.yaml"
    path.write_text(text, encoding="utf-8")
    return str(path)


@pytest.mark.asyncio
async def test_loader_skips_to_menu_when_login_disabled(isolated_home):
    config_path = _write_config(
        isolated_home,
        """
meta:
  name: "NoLogin"
boot:
  splash:
    duration_ms: 50
login:
  enabled: false
menu:
  items:
    - id: hello
      label: "Say Hello"
      type: command
      exec: "echo hi"
""",
    )
    app = CyberDeckApp(config_path=config_path, windowed=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        # Skip the splash; with login disabled this must land on the menu,
        # not the login screen.
        await pilot.press("space")
        await pilot.pause()
        assert isinstance(app.screen, MenuScreen)
        assert app.screen.query_one("#menu-btn-hello") is not None


@pytest.mark.asyncio
async def test_pin_auth_routes_to_menu(isolated_home):
    config_path = _write_config(
        isolated_home,
        """
meta:
  name: "WithLogin"
boot:
  splash:
    duration_ms: 50
login:
  enabled: true
  method: pin
  pin_length: 4
menu:
  items:
    - id: hello
      label: "Hello"
      type: command
      exec: "echo hi"
""",
    )
    app = CyberDeckApp(config_path=config_path, windowed=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("space")  # skip splash -> login
        await pilot.pause()
        from src.screens.login import LoginScreen

        assert isinstance(app.screen, LoginScreen)
        # Default PIN is "0000": press the '0' key four times. Use Button.press()
        # rather than pilot.click() — repeated clicks on the same coordinate are
        # intermittently coalesced/dropped by the test driver.
        login = app.screen
        for _ in range(4):
            login.query_one("#btn-0", Button).press()
            await pilot.pause()
        await pilot.pause()
        assert isinstance(app.screen, MenuScreen)


@pytest.mark.asyncio
async def test_pin_auth_via_physical_keyboard(isolated_home):
    """A physical keyboard (e.g. the Crowview Note) must drive the PIN pad.

    A bare Linux VT delivers no xterm mouse events, so the pad has to accept
    digit/backspace keys — not just on-screen button presses.
    """
    config_path = _write_config(
        isolated_home,
        """
meta:
  name: "WithLogin"
boot:
  splash:
    duration_ms: 50
login:
  enabled: true
  method: pin
  pin_length: 4
menu:
  items:
    - id: hello
      label: "Hello"
      type: command
      exec: "echo hi"
""",
    )
    app = CyberDeckApp(config_path=config_path, windowed=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("space")  # skip splash -> login
        await pilot.pause()
        from src.screens.login import LoginScreen

        assert isinstance(app.screen, LoginScreen)
        # Default PIN is "0000". A stray digit + backspace must correct cleanly,
        # then four digits auto-submit and route to the menu.
        await pilot.press("9", "backspace", "0", "0", "0", "0")
        await pilot.pause()
        assert isinstance(app.screen, MenuScreen)


class _ScreenHarness(App):
    def __init__(self, screen) -> None:
        self._screen = screen
        super().__init__()

    def on_mount(self) -> None:
        self.push_screen(self._screen)


def _heading(screen) -> str:
    return str(screen.query_one("#login-heading", Static).render())


@pytest.mark.asyncio
async def test_login_password_mode_switch(isolated_home):
    """LOGIC-01/GAP-3: switching to password mode updates the heading and mounts
    an on-screen keyboard (which previously crashed on mount)."""
    screen = LoginScreen(method="pin", allow_password_fallback=True)
    app = _ScreenHarness(screen)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert _heading(screen) == "Enter PIN"

        screen.query_one("#btn-password-mode", Button).press()
        await pilot.pause()
        assert _heading(screen) == "Enter Password"
        assert screen.query_one("#osk", OnScreenKeyboard) is not None


@pytest.mark.asyncio
async def test_login_password_cleared_on_mode_switch(isolated_home):
    """BUG-05: a partially-typed password must not survive a switch back to PIN."""
    screen = LoginScreen(method="pin", allow_password_fallback=True)
    app = _ScreenHarness(screen)
    async with app.run_test() as pilot:
        await pilot.pause()
        screen.query_one("#btn-password-mode", Button).press()
        await pilot.pause()
        screen.password_value = "secret"
        screen.query_one("#btn-pin-mode", Button).press()
        await pilot.pause()
        assert screen.password_value == ""
