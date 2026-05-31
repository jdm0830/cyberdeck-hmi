"""Tests for network modes: interface detection, script builders, and the screen."""

from __future__ import annotations

import pytest
from textual.app import App
from textual.widgets import Button

from src.screens.network_modes import NetworkModesScreen
from src.services import network_modes as nm
from src.widgets.setting_row import CycleRow


class TestIfaceDetection:
    def test_filters_to_physical_ethernet(self):
        entries = [
            ("lo", False, False, False, "772"),
            ("eth0", True, False, False, "1"),
            ("eth1", True, False, False, "1"),
            ("wlan0", True, True, False, "1"),  # wifi
            ("docker0", False, False, True, "1"),  # bridge
            ("veth9", False, False, False, "1"),  # virtual (no device)
            ("cdbr0", False, False, True, "1"),  # our bridge
        ]
        assert nm.ethernet_ifaces_from(entries) == ["eth0", "eth1"]

    def test_list_runs_on_host(self):
        assert isinstance(nm.list_ethernet_ifaces(), list)
        assert isinstance(nm.list_wifi_ifaces(), list)


class TestScriptBuilders:
    def test_hotspot(self):
        s = nm.hotspot_script("wlan0", "Deck", "secretpw1")
        assert "nmcli device wifi hotspot ifname wlan0" in s
        assert "ssid Deck" in s and "password secretpw1" in s

    def test_share_uses_nm_shared(self):
        s = nm.share_script("eth1")
        assert "ipv4.method shared" in s and "ifname eth1" in s
        assert f"nmcli connection up {nm.SHARE_CON}" in s

    def test_bridge_sniff_is_transparent_inline(self):
        s = nm.bridge_script("eth0", "eth1", "sniff")
        # both ports enslaved to the bridge, bridge brought up, no IP assigned
        assert f"ip link set eth0 master {nm.BRIDGE}" in s
        assert f"ip link set eth1 master {nm.BRIDGE}" in s
        assert f"ip link set {nm.BRIDGE} up" in s
        assert "ip addr add" not in s  # stealth: no IP on the bridge
        assert f"tcpdump -i {nm.BRIDGE}" in s

    def test_bridge_mitm_uses_bettercap(self):
        s = nm.bridge_script("eth0", "eth1", "mitm")
        assert f"bettercap -iface {nm.BRIDGE}" in s

    def test_stop_tears_everything_down(self):
        s = nm.stop_script()
        assert f"ip link del {nm.BRIDGE}" in s
        assert f"nmcli connection delete {nm.SHARE_CON}" in s
        assert f"nmcli connection down {nm.HOTSPOT_CON}" in s
        assert "nomaster" in s

    def test_build_script_dispatch(self):
        kw = {"wlan": "wlan0", "eth_a": "eth0", "eth_b": "eth1", "uplink_lan": "eth0"}
        assert "hotspot" in nm.build_script("hotspot", **kw)
        assert "shared" in nm.build_script("share", **kw)
        assert "tcpdump" in nm.build_script("bridge-sniff", **kw)
        assert "bettercap" in nm.build_script("bridge-mitm", **kw)
        assert "ip link del" in nm.build_script("off", **kw)


class _Mounts(App):
    def __init__(self, screen) -> None:
        self._screen = screen
        super().__init__()

    def on_mount(self) -> None:
        self.push_screen(self._screen)


@pytest.mark.asyncio
async def test_screen_mounts_and_selects_mode(monkeypatch):
    monkeypatch.setattr(nm, "list_ethernet_ifaces", lambda: ["eth0", "eth1"])
    monkeypatch.setattr(nm, "list_wifi_ifaces", lambda: ["wlan0"])
    screen = NetworkModesScreen()
    async with _Mounts(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        assert screen.eth_a == "eth0" and screen.eth_b == "eth1" and screen.wlan == "wlan0"
        # Cycle Mode forward once: Wi-Fi Hotspot -> Share.
        mode_row = next(r for r in screen.query(CycleRow) if r.field == "mode")
        mode_row.query_one("#row-next").press()
        await pilot.pause()
        assert screen.mode == "share"


@pytest.mark.asyncio
async def test_start_builds_script_for_mode(monkeypatch):
    monkeypatch.setattr(nm, "list_ethernet_ifaces", lambda: ["eth0", "eth1"])
    monkeypatch.setattr(nm, "list_wifi_ifaces", lambda: ["wlan0"])
    # Capture the launched script instead of pushing a real TerminalScreen
    # (which would call App.suspend(), unsupported under run_test).
    captured: list[str] = []
    monkeypatch.setattr(NetworkModesScreen, "_run", lambda self, script: captured.append(script))

    screen = NetworkModesScreen()
    async with _Mounts(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        screen.mode = "bridge-sniff"
        screen.query_one("#btn-start", Button).press()
        await pilot.pause()
        assert captured and "cdbr0" in captured[0] and "tcpdump -i cdbr0" in captured[0]
        # Stop builds the teardown script.
        screen.query_one("#btn-stop", Button).press()
        await pilot.pause()
        assert "ip link del cdbr0" in captured[1]
