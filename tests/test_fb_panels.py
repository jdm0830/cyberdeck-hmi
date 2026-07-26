# Tests — fb HMI data-driven service screens (Controls, Network)

from __future__ import annotations

from src.fb import layout, panels
from src.fb.models import ScreenDef
from src.fb.paginate import expand


def _built(d: dict) -> ScreenDef:
    return ScreenDef.model_validate(layout.apply(d)).resolve()


def test_controls_shows_live_radio_and_volume_state(monkeypatch) -> None:
    monkeypatch.setattr(
        "src.services.quick_controls.radio_states",
        lambda: {"wifi": False, "bluetooth": True},  # wifi on, bt off
    )
    monkeypatch.setattr("src.services.quick_controls.airplane_engaged", lambda s: False)
    monkeypatch.setattr("src.services.quick_controls.get_volume", lambda: 42)
    s = _built(panels.controls_screen())
    labels = {r.id: r.text["value"] for r in expand(s, 0).regions if r.id.endswith("-label")}
    assert labels["tile-wifi-label"] == "Wi-Fi ON"
    assert labels["tile-bt-label"] == "Bluetooth OFF"
    assert labels["tile-air-label"] == "Airplane OFF"
    assert labels["tile-vol-label"] == "Volume 42%"
    # tiles are actionable (ctl:*) and there's a bottom-bar Back.
    actions = {r.touch["action"] for r in expand(s, 0).regions if r.touch}
    assert {"ctl:wifi", "ctl:bluetooth", "ctl:airplane", "ctl:volume", "back"} <= actions


def test_controls_wifi_on_tile_is_accent_filled(monkeypatch) -> None:
    monkeypatch.setattr(
        "src.services.quick_controls.radio_states", lambda: {"wifi": False, "bluetooth": False}
    )
    monkeypatch.setattr("src.services.quick_controls.airplane_engaged", lambda s: False)
    monkeypatch.setattr("src.services.quick_controls.get_volume", lambda: 10)
    wifi = next(
        r for r in expand(_built(panels.controls_screen()), 0).regions if r.id == "tile-wifi"
    )
    assert wifi.fill == "accent"  # ON => green tile


def test_network_lists_interfaces_with_ip(monkeypatch) -> None:
    from src.services.netinfo import NetIface

    monkeypatch.setattr(
        "src.services.netinfo.list_interfaces",
        lambda: [NetIface(name="wlan0", kind="wifi", ip="192.168.1.5", up=True, ssid="home")],
    )
    s = _built(panels.network_screen())
    ip = next(r for r in s.regions if r.id == "ip-wlan0")
    assert ip.text["value"] == "192.168.1.5"  # the real IP the statusbar hides
    label = next(r for r in s.regions if r.id == "if-wlan0")
    assert "home" in label.text["value"]  # SSID shown as the label


def test_network_offline_when_no_interfaces(monkeypatch) -> None:
    monkeypatch.setattr("src.services.netinfo.list_interfaces", lambda: [])
    s = _built(panels.network_screen())
    assert any(r.id == "offline" for r in s.regions)


def test_clipboard_lists_persisted_entries(monkeypatch) -> None:
    from src.services.clipboard import ClipboardState, ClipEntry

    state = ClipboardState(
        entries=[ClipEntry(value="192.168.220.239"), ClipEntry(value="nmap -sn")]
    )
    monkeypatch.setattr("src.services.clipboard.ClipboardStore.load", lambda self: state)
    s = _built(panels.clipboard_screen())
    assert s.id == "clipboard"
    actions = {r.touch["action"] for r in expand(s, 0).regions if r.touch}
    assert {"clip:0", "clip:1", "back"} <= actions
    labels = [r.text["value"] for r in expand(s, 0).regions if r.id.endswith("-label")]
    assert "192.168.220.239" in labels


def test_clipboard_empty_state(monkeypatch) -> None:
    from src.services.clipboard import ClipboardState

    monkeypatch.setattr("src.services.clipboard.ClipboardStore.load", lambda self: ClipboardState())
    s = _built(panels.clipboard_screen())
    assert any(r.id == "empty" for r in s.regions)


def test_screen_source_routes_dynamic_and_falls_back() -> None:
    assert panels.screen_source("controls") is not None
    assert panels.screen_source("network") is not None
    assert panels.screen_source("clipboard") is not None
    assert panels.screen_source("power") is None  # static YAML handles this one
