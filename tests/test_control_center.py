"""Tests for the Control Center screen and quick-controls service."""

from __future__ import annotations

import pytest
from textual.app import App

from src.services import quick_controls as qc
from src.services.backlight import Backlight

# --------------------------------------------------------------------------- #
# service: rfkill parsing
# --------------------------------------------------------------------------- #


def test_parse_rfkill_json_wrapped():
    text = (
        '{"rfkilldevices":['
        '{"id":0,"type":"wlan","soft":"unblocked","hard":"unblocked"},'
        '{"id":1,"type":"bluetooth","soft":"blocked","hard":"unblocked"}]}'
    )
    parsed = qc.parse_rfkill_json(text)
    assert parsed["wifi"] is False  # unblocked -> on
    assert parsed["bluetooth"] is True  # blocked -> off


def test_parse_rfkill_json_boolean_form():
    text = '[{"type":"wlan","soft":true,"hard":false}]'
    parsed = qc.parse_rfkill_json(text)
    assert parsed["wifi"] is True


def test_parse_rfkill_json_garbage():
    assert qc.parse_rfkill_json("not json") == {}
    assert qc.parse_rfkill_json("") == {}


def test_airplane_engaged_logic():
    assert qc.airplane_engaged({"wifi": True, "bluetooth": True}) is True
    assert qc.airplane_engaged({"wifi": True, "bluetooth": False}) is False
    assert qc.airplane_engaged({"wifi": None, "bluetooth": None}) is None


# --------------------------------------------------------------------------- #
# service: volume parsing
# --------------------------------------------------------------------------- #


def test_parse_amixer():
    text = "  Front Left: Playback 65536 [75%] [on]\n"
    assert qc.parse_amixer(text) == 75
    assert qc.parse_amixer("no percent here") is None


def test_parse_wpctl():
    assert qc.parse_wpctl("Volume: 0.55") == 55
    assert qc.parse_wpctl("Volume: 1.00 [MUTED]") == 100
    assert qc.parse_wpctl("nope") is None


def test_set_radio_no_tool(monkeypatch):
    # Force every source to look absent -> graceful False/None. radio_states now
    # reads /sys/class/rfkill first, so stub that empty AND the rfkill binary.
    monkeypatch.setattr(qc, "_have", lambda _tool: False)
    monkeypatch.setattr(qc, "_rfkill_sysfs", lambda: {})
    monkeypatch.setattr(qc, "_run", lambda *a, **k: None)
    assert qc.set_radio("wifi", on=True) is False
    assert qc.get_volume() is None
    assert qc.volume_backend() is None
    states = qc.radio_states()
    assert states == {"wifi": None, "bluetooth": None}


# --------------------------------------------------------------------------- #
# screen mount + interaction
# --------------------------------------------------------------------------- #


class _Mounts(App):
    def __init__(self, screen) -> None:
        self._screen = screen
        super().__init__()

    def on_mount(self) -> None:
        self.push_screen(self._screen)


@pytest.mark.asyncio
async def test_control_center_mounts_without_tools(monkeypatch):
    # No rfkill / volume backend, no backlight -> still mounts cleanly.
    monkeypatch.setattr(qc, "_have", lambda _tool: False)
    from src.screens.control_center import ControlCenterScreen

    screen = ControlCenterScreen(backlight=None)
    async with _Mounts(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        assert screen.query_one("#cc-header")


@pytest.mark.asyncio
async def test_control_center_brightness_button(tmp_path, monkeypatch):
    monkeypatch.setattr(qc, "_have", lambda _tool: False)
    from src.screens.control_center import ControlCenterScreen

    dev = tmp_path / "bl0"
    dev.mkdir()
    (dev / "max_brightness").write_text("100")
    (dev / "brightness").write_text("50")
    screen = ControlCenterScreen(backlight=Backlight(dev))
    async with _Mounts(screen).run_test(size=(60, 24)) as pilot:
        await pilot.pause()
        from textual.widgets import Button

        screen.query_one("#cc-bright-down", Button).press()
        await pilot.pause()
        assert int((dev / "brightness").read_text()) < 50  # write happened
