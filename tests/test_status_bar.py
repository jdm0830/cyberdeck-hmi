"""Tests for netinfo parsers and the global status bar."""

from __future__ import annotations

import pytest
from textual.app import App
from textual.widgets import Static

from src.services import netinfo
from src.widgets.status_bar import StatusBar


class TestNetinfo:
    def test_parse_default_iface(self):
        text = (
            "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\n"
            "wlan0\t00000000\t0102A8C0\t0003\t0\t0\t600\t00000000\n"
            "eth0\t000AA8C0\t00000000\t0001\t0\t0\t0\t00FFFFFF\n"
        )
        assert netinfo.parse_default_iface(text) == "wlan0"

    def test_parse_default_iface_none(self):
        text = "Iface\tDestination\tGateway\neth0\t000AA8C0\t00000000\n"
        assert netinfo.parse_default_iface(text) is None

    def test_parse_wireless_ifaces(self):
        text = "Inter-| sta-|   quality\n face | tus | link\nwlan0: 0000   70.\nwlan1: 0000   55.\n"
        assert netinfo.parse_wireless_ifaces(text) == {"wlan0", "wlan1"}

    def test_network_status_runs(self):
        # Returns a string on any host (real IP or "offline").
        assert isinstance(netinfo.network_status(), str)


class _Mounts(App):
    def __init__(self, screen) -> None:
        self._screen = screen
        super().__init__()

    def on_mount(self) -> None:
        self.push_screen(self._screen)


@pytest.mark.asyncio
async def test_status_bar_renders_clock_and_net(monkeypatch):
    monkeypatch.setattr(netinfo, "network_status", lambda: "wlan0 10.0.0.5")
    monkeypatch.setattr(netinfo, "is_wifi", lambda: True)

    from textual.screen import Screen

    class _S(Screen):
        def compose(self):
            yield StatusBar()

    async with _Mounts(_S()).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        bar = pilot.app.screen.query_one(StatusBar)
        left = str(bar.query_one("#sb-left", Static).render())
        right = str(bar.query_one("#sb-right", Static).render())
        assert "10.0.0.5" in left and "📶" in left
        # Right side is HH:MM (optionally prefixed with the jobs counter).
        assert ":" in right


@pytest.mark.asyncio
async def test_status_bar_offline(monkeypatch):
    monkeypatch.setattr(netinfo, "network_status", lambda: "offline")
    monkeypatch.setattr(netinfo, "is_wifi", lambda: False)

    from textual.screen import Screen

    class _S(Screen):
        def compose(self):
            yield StatusBar()

    async with _Mounts(_S()).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        bar = pilot.app.screen.query_one(StatusBar)
        assert "offline" in str(bar.query_one("#sb-left", Static).render())


@pytest.mark.asyncio
async def test_navigable_screens_have_status_bar(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    monkeypatch.setenv("CYBERDECK_INPUT_MAP", str(tmp_path / "m.json"))
    cfg = tmp_path / "c.yaml"
    cfg.write_text("login:\n  enabled: false\nboot:\n  splash:\n    duration_ms: 20\n")

    from src.app import CyberDeckApp

    app = CyberDeckApp(config_path=str(cfg), windowed=True)
    async with app.run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        await pilot.press("space")
        await pilot.pause()
        assert app.screen.query(StatusBar)  # menu has it
        app.screen.query_one("#menu-btn-get-started").press()
        await pilot.pause()
        assert app.screen.query(StatusBar)  # welcome has it
