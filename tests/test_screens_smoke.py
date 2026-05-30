"""Lightweight smoke tests: every screen imports and instantiates."""

from src.models import Config
from src.screens.confirm import ConfirmScreen
from src.screens.loader import LoaderScreen
from src.screens.login import LoginScreen
from src.screens.menu import MenuScreen
from src.screens.terminal import TerminalScreen


class TestScreensInstantiate:
    def test_loader_screen(self):
        s = LoaderScreen(duration_ms=100)
        assert s.logo_text == "CyberDeckOS"
        assert hasattr(s, "compose")

    def test_login_screen_pin_mode(self):
        s = LoginScreen(method="pin", pin_length=4)
        assert s.method == "pin"
        assert s.pin_length == 4
        assert hasattr(s, "compose")

    def test_login_screen_password_mode(self):
        s = LoginScreen(method="password")
        assert s.method == "password"

    def test_confirm_screen(self):
        s = ConfirmScreen(title="Reboot?", message="Shut down?")
        assert s.title_text == "Reboot?"
        assert s.message_text == "Shut down?"

    def test_terminal_screen(self):
        s = TerminalScreen(command="htop")
        assert s.command == "htop"
        assert s.detach is False

    def test_terminal_screen_detached(self):
        s = TerminalScreen(command="sleep 1", detach=True)
        assert s.detach is True

    def test_menu_screen_with_items(self):
        cfg = Config(
            meta={"name": "TestDeck"},
            menu={
                "style": "grid",
                "columns": 2,
                "items": [
                    {"id": "a", "label": "Alpha", "type": "command", "exec": "echo hello"},
                ],
            },
        )
        s = MenuScreen(config=cfg)
        assert len(s._root_items) == 1
        assert s._root_items[0].label == "Alpha"

    def test_menu_screen_empty(self):
        cfg = Config(meta={"name": "Empty"}, menu={"style": "grid", "columns": 2, "items": []})
        s = MenuScreen(config=cfg)
        assert s._root_items == []
