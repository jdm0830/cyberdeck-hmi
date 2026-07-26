# Tests — Bluetooth service (bluetoothctl parsing) + fb panel (screen, actions)

from __future__ import annotations

import pytest

from src.fb import bluetooth_panel as panel
from src.services import bluetooth as bt

DEVICES = "Device AA:BB:CC:DD:EE:01 Magic Keyboard\nDevice AA:BB:CC:DD:EE:02 Pixel Buds\n"
SHOW = "Controller 9C:04:B6:9D:31:D2 (public)\n\tName: a7s\n\tPowered: yes\n\tPairable: no\n"
INFO_KBD = (
    "Device AA:BB:CC:DD:EE:01\n\tName: Magic Keyboard\n\tIcon: input-keyboard\n\tConnected: yes\n"
)


# ── pure parsers ─────────────────────────────────────────────────────────────


def test_parse_devices() -> None:
    assert bt.parse_devices(DEVICES) == [
        ("AA:BB:CC:DD:EE:01", "Magic Keyboard"),
        ("AA:BB:CC:DD:EE:02", "Pixel Buds"),
    ]


def test_parse_devices_nameless_falls_back_to_mac() -> None:
    assert bt.parse_devices("Device AA:BB:CC:DD:EE:03 ") == [
        ("AA:BB:CC:DD:EE:03", "AA:BB:CC:DD:EE:03")
    ]


def test_parse_info() -> None:
    info = bt.parse_info(INFO_KBD)
    assert info["name"] == "Magic Keyboard"
    assert info["connected"] == "yes"
    assert info["icon"] == "input-keyboard"


def test_device_kind() -> None:
    assert bt.device_kind("Magic Keyboard", {"icon": "input-keyboard"}) == "keyboard"
    assert bt.device_kind("Pixel Buds", {"icon": "audio-headset"}) == "audio"
    assert bt.device_kind("Some Mouse") == "mouse"
    assert bt.device_kind("Unknown Thing") == "device"


# ── ops with an injected runner ──────────────────────────────────────────────


def _runner(mapping: dict[str, str]):
    def run(args: list[str]) -> str:
        return mapping.get(" ".join(args), "")

    return run


def test_adapter_and_power() -> None:
    run = _runner({"show": SHOW})
    assert bt.adapter_present(run) is True
    assert bt.adapter_powered(run) is True


def test_list_and_filters() -> None:
    run = _runner(
        {
            "devices": DEVICES,
            "devices Paired": "Device AA:BB:CC:DD:EE:01 Magic Keyboard\n",
            "devices Connected": "Device AA:BB:CC:DD:EE:01 Magic Keyboard\n",
        }
    )
    assert len(bt.list_devices(run)) == 2
    assert bt.paired_macs(run) == {"AA:BB:CC:DD:EE:01"}
    assert bt.connected_macs(run) == {"AA:BB:CC:DD:EE:01"}


def test_connect_disconnect_pass_mac() -> None:
    seen: list[list[str]] = []

    def run(args: list[str]) -> str:
        seen.append(args)
        return ""

    bt.connect("AA:BB:CC:DD:EE:01", run)
    bt.disconnect("AA:BB:CC:DD:EE:01", run)
    assert seen == [["connect", "AA:BB:CC:DD:EE:01"], ["disconnect", "AA:BB:CC:DD:EE:01"]]


def test_scan_spawns_timed_discovery() -> None:
    calls: list[list[str]] = []
    bt.scan(8, spawn=calls.append)
    assert calls == [["--timeout", "8", "scan", "on"]]


def test_pair_command_includes_mac() -> None:
    cmd = bt.pair_command("AA:BB:CC:DD:EE:01")
    assert "pair AA:BB:CC:DD:EE:01" in cmd and "trust AA:BB:CC:DD:EE:01" in cmd


# ── screen builder + actions (service monkeypatched) ─────────────────────────


@pytest.fixture
def fake_bt(monkeypatch: pytest.MonkeyPatch) -> list:
    """Patch the bluetooth service; return a list capturing connect/disconnect."""
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(bt, "adapter_present", lambda *a, **k: True)
    monkeypatch.setattr(bt, "power_on", lambda *a, **k: None)
    monkeypatch.setattr(
        bt,
        "list_devices",
        lambda *a, **k: [
            ("AA:BB:CC:DD:EE:01", "Magic Keyboard"),
            ("AA:BB:CC:DD:EE:02", "Pixel Buds"),
        ],
    )
    monkeypatch.setattr(bt, "paired_macs", lambda *a, **k: {"AA:BB:CC:DD:EE:01"})
    monkeypatch.setattr(bt, "connected_macs", lambda *a, **k: {"AA:BB:CC:DD:EE:01"})
    monkeypatch.setattr(bt, "scan", lambda *a, **k: calls.append(("scan", "")))
    monkeypatch.setattr(bt, "connect", lambda mac, *a, **k: calls.append(("connect", mac)))
    monkeypatch.setattr(bt, "disconnect", lambda mac, *a, **k: calls.append(("disconnect", mac)))
    return calls


def test_bluetooth_screen_lists_devices_with_status(fake_bt: list) -> None:
    screen = panel.bluetooth_screen()
    from src.fb import layout
    from src.fb.models import ScreenDef

    ScreenDef.model_validate(layout.apply(dict(screen))).resolve()  # loads like the runtime
    ids = [i["id"] for i in screen["items"]]
    assert ids[:2] == ["scan", "refresh"]
    kbd = next(i for i in screen["items"] if i["label"] == "Magic Keyboard")
    assert kbd["action"] == "bt:disconnect:AA:BB:CC:DD:EE:01" and kbd["badge"] == "conn"
    buds = next(i for i in screen["items"] if i["label"] == "Pixel Buds")
    assert buds["action"] == "bt:pair:AA:BB:CC:DD:EE:02" and buds["badge"] == "new"


def test_bluetooth_screen_no_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bt, "adapter_present", lambda *a, **k: False)
    screen = panel.bluetooth_screen()
    assert "items" not in screen  # a plain notice, not a grid
    assert any("adapter" in r.get("text", {}).get("value", "").lower() for r in screen["regions"])


def test_bt_action_connect_and_refresh(fake_bt: list) -> None:
    out = panel.bt_action("connect:AA:BB:CC:DD:EE:01")
    assert out is not None and out["id"] == "bluetooth"  # rebuilt screen
    assert ("connect", "AA:BB:CC:DD:EE:01") in fake_bt
    assert panel.bt_action("scan") is not None and ("scan", "") in fake_bt
    assert panel.bt_action("refresh") is not None


def test_bt_action_pair_and_unknown_return_none(fake_bt: list) -> None:
    assert panel.bt_action("pair:AA:BB:CC:DD:EE:02") is None
    assert panel.bt_action("bogus") is None
