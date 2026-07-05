"""Tests for the VPN / Tailscale service parser and the VpnScreen mount."""

from __future__ import annotations

import json

import pytest
from textual.app import App
from textual.widgets import Button, Static

from src.screens.vpn_screen import VpnScreen
from src.services import vpn

# --------------------------------------------------------------------------- #
# sample `tailscale status --json` payloads
# --------------------------------------------------------------------------- #

_RUNNING = json.dumps(
    {
        "BackendState": "Running",
        "Self": {
            "HostName": "cyberdeck",
            "TailscaleIPs": ["100.64.0.5", "fd7a:115c:a1e0::5"],
        },
    }
)

_STOPPED = json.dumps(
    {
        "BackendState": "Stopped",
        "Self": {"HostName": "cyberdeck", "TailscaleIPs": []},
    }
)


# --------------------------------------------------------------------------- #
# parser unit tests
# --------------------------------------------------------------------------- #


def test_parse_running():
    st = vpn.parse_status(_RUNNING)
    assert st.available is True
    assert st.connected is True
    assert st.backend_state == "Running"
    assert st.self_ip == "100.64.0.5"
    assert st.hostname == "cyberdeck"


def test_parse_stopped():
    st = vpn.parse_status(_STOPPED)
    assert st.available is True
    assert st.connected is False
    assert st.backend_state == "Stopped"
    assert st.self_ip == ""


def test_parse_empty_is_unavailable():
    st = vpn.parse_status("")
    assert st.available is False
    assert st.note


def test_parse_garbage_is_unavailable():
    st = vpn.parse_status("not json {{{")
    assert st.available is False


def test_parse_non_object_is_unavailable():
    st = vpn.parse_status("[1, 2, 3]")
    assert st.available is False


def test_read_status_without_binary(monkeypatch):
    monkeypatch.setattr(vpn.shutil, "which", lambda _name: None)
    st = vpn.read_status()
    assert st.available is False
    assert "not installed" in st.note


# --------------------------------------------------------------------------- #
# screen mount
# --------------------------------------------------------------------------- #


class _Mounts(App):
    def __init__(self, screen) -> None:
        self._screen = screen
        super().__init__()

    def on_mount(self) -> None:
        self.push_screen(self._screen)


@pytest.mark.asyncio
async def test_vpn_screen_mounts_connected(monkeypatch):
    monkeypatch.setattr(vpn, "read_status", lambda: vpn.parse_status(_RUNNING))
    screen = VpnScreen()
    async with _Mounts(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        body = screen.query_one("#vpn-body", Static)
        assert "Running" in str(body.render())
        assert "100.64.0.5" in str(body.render())
        # Toggle enabled and reads "Disconnect" when the link is up.
        toggle = screen.query_one("#btn-toggle", Button)
        assert toggle.disabled is False
        assert str(toggle.label) == "Disconnect"


@pytest.mark.asyncio
async def test_vpn_screen_not_installed(monkeypatch):
    monkeypatch.setattr(
        vpn,
        "read_status",
        lambda: vpn.VpnStatus(available=False, note="tailscale not installed"),
    )
    screen = VpnScreen()
    async with _Mounts(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        body = screen.query_one("#vpn-body", Static)
        assert "not available" in str(body.render())
        # The connect/disconnect toggle is disabled when the binary is absent.
        assert screen.query_one("#btn-toggle", Button).disabled is True


@pytest.mark.asyncio
async def test_vpn_refresh_reloads(monkeypatch):
    monkeypatch.setattr(vpn, "read_status", lambda: vpn.parse_status(_STOPPED))
    screen = VpnScreen()
    async with _Mounts(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        screen.query_one("#btn-refresh", Button).press()
        await pilot.pause()
        body = screen.query_one("#vpn-body", Static)
        assert "Stopped" in str(body.render())
