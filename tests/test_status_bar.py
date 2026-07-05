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
async def test_status_bar_renders_icons_and_clock(monkeypatch):
    # Icons only (no IP text), and each segment is a click link to its screen.
    monkeypatch.setattr(netinfo, "status_icons", lambda: "🌐 📶 🖧")

    from textual.screen import Screen

    class _S(Screen):
        def compose(self):
            yield StatusBar()

    async with _Mounts(_S()).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        bar = pilot.app.screen.query_one(StatusBar)
        left = str(bar.query_one("#sb-left", Static).render())
        right = str(bar.query_one("#sb-right", Static).render())
        assert "📶" in left and "🖧" in left
        assert "10.0.0.5" not in left  # no IP text on the bar
        assert ":" in right  # HH:MM


@pytest.mark.asyncio
async def test_status_bar_offline(monkeypatch):
    monkeypatch.setattr(netinfo, "status_icons", lambda: "✖")

    from textual.screen import Screen

    class _S(Screen):
        def compose(self):
            yield StatusBar()

    async with _Mounts(_S()).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        bar = pilot.app.screen.query_one(StatusBar)
        assert "✖" in str(bar.query_one("#sb-left", Static).render())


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


# --------------------------------------------------------------------------- #
# dynamic interface enumeration
# --------------------------------------------------------------------------- #

_IP_ADDR = """\
1: lo    inet 127.0.0.1/8 scope host lo\\       valid_lft forever
2: wlp194s0    inet 192.168.220.236/24 brd 192.168.220.255 scope global wlp194s0
3: eth1    inet 10.0.0.5/24 brd 10.0.0.255 scope global eth1
"""


def test_parse_ip_addr():
    ips = netinfo.parse_ip_addr(_IP_ADDR)
    assert ips == {"lo": "127.0.0.1", "wlp194s0": "192.168.220.236", "eth1": "10.0.0.5"}


def test_build_interfaces_classifies_and_filters():
    names = ["lo", "wlp194s0", "eth1", "eth2", "docker0"]
    ips = {"wlp194s0": "192.168.220.236", "eth1": "10.0.0.5"}
    wireless = {"wlp194s0"}
    operstates = {"eth2": "down", "docker0": "up"}
    physical = {"wlp194s0", "eth1", "eth2"}  # docker0 is virtual -> dropped
    ifaces = netinfo.build_interfaces(names, ips, wireless, operstates, physical)
    by_name = {i.name: i for i in ifaces}
    assert set(by_name) == {"wlp194s0", "eth1", "eth2"}  # lo + docker0 filtered
    assert by_name["wlp194s0"].kind == "wifi" and by_name["wlp194s0"].up
    assert by_name["eth1"].kind == "ethernet" and by_name["eth1"].ip == "10.0.0.5"
    assert by_name["eth2"].up is False  # down, no IP


@pytest.mark.asyncio
async def test_network_screen_mounts_and_lists(monkeypatch):
    from src.screens.network import NetworkScreen

    monkeypatch.setattr(netinfo, "primary_ip", lambda: "192.168.220.236")
    monkeypatch.setattr(
        netinfo,
        "list_interfaces",
        lambda: [
            netinfo.NetIface("wlp194s0", "wifi", "192.168.220.236", True, ssid="home"),
            netinfo.NetIface("eth1", "ethernet", "10.0.0.5", True),
            netinfo.NetIface("eth2", "ethernet", None, False),
        ],
    )
    async with _Mounts(NetworkScreen()).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        body = str(pilot.app.screen.query_one("#net-body", Static).render())
        assert "home" in body and "eth1" in body and "eth2" in body
        assert "10.0.0.5" in body
