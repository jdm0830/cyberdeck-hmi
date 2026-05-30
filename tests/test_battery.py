"""Tests for the power/battery service parsers and the BatteryScreen."""

from __future__ import annotations

import pytest
from textual.app import App
from textual.widgets import Static

from src.services import power


def _make_battery(dir_, files: dict[str, str]) -> None:
    dir_.mkdir(parents=True, exist_ok=True)
    for name, value in files.items():
        (dir_ / name).write_text(value)


# --------------------------------------------------------------------------- #
# pure parse helpers
# --------------------------------------------------------------------------- #


def test_percent_prefers_capacity():
    assert power.percent_from(87, 1, 2) == 87
    assert power.percent_from(150, None, None) == 100  # clamped
    assert power.percent_from(-5, None, None) == 0


def test_percent_from_now_full():
    assert power.percent_from(None, 50, 100) == 50
    assert power.percent_from(None, 3, 4) == 75


def test_percent_from_nothing():
    assert power.percent_from(None, None, None) is None
    assert power.percent_from(None, 5, 0) is None  # avoid div-by-zero


def test_runtime_discharging():
    # 50 µAh remaining at 100 µA -> 0.5h -> 30 min
    assert power.runtime_minutes(50, 100, charging=False, full=100) == 30


def test_runtime_charging():
    # (100-25)=75 µWh to full at 150 µW -> 0.5h -> 30 min
    assert power.runtime_minutes(25, 150, charging=True, full=100) == 30


def test_runtime_no_rate():
    assert power.runtime_minutes(50, 0, charging=False, full=100) is None
    assert power.runtime_minutes(50, None, charging=False, full=100) is None


def test_format_runtime():
    assert power.format_runtime(None) == "—"
    assert power.format_runtime(45) == "45m"
    assert power.format_runtime(90) == "1h 30m"


def test_read_battery_charge_based(tmp_path):
    d = tmp_path / "BAT0"
    _make_battery(
        d,
        {
            "type": "Battery",
            "status": "Discharging",
            "capacity": "80",
            "voltage_now": "12000000",  # 12 V
            "current_now": "500000",  # 0.5 A
            "charge_now": "5000000",
            "charge_full": "10000000",
        },
    )
    bat = power.read_battery(d)
    assert bat.percent == 80
    assert bat.status == "Discharging"
    assert not bat.charging
    assert bat.voltage_v == 12.0
    assert bat.current_a == 0.5
    # 5,000,000 µAh at 500,000 µA -> 10h -> 600 min
    assert bat.runtime_min == 600


def test_read_battery_energy_based_charging(tmp_path):
    d = tmp_path / "BAT1"
    _make_battery(
        d,
        {
            "type": "Battery",
            "status": "Charging",
            "energy_now": "5000000",
            "energy_full": "10000000",
            "power_now": "1000000",
        },
    )
    bat = power.read_battery(d)
    assert bat.charging
    assert bat.percent == 50  # derived from energy_now/full (no capacity)
    # (10M-5M)=5M µWh at 1M µW -> 5h -> 300 min
    assert bat.runtime_min == 300


def test_discover_skips_mains(tmp_path):
    root = tmp_path / "power_supply"
    _make_battery(root / "AC", {"type": "Mains", "online": "1"})
    _make_battery(root / "BAT0", {"type": "Battery", "status": "Full", "capacity": "100"})
    bat = power.discover(root=root)
    assert bat is not None
    assert bat.name == "BAT0"
    assert bat.charging  # Full counts as charging


def test_discover_none_when_no_battery(tmp_path):
    assert power.discover(root=tmp_path / "nope") is None
    root = tmp_path / "power_supply"
    _make_battery(root / "AC", {"type": "Mains"})
    assert power.discover(root=root) is None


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
async def test_battery_screen_with_fake_sysfs(tmp_path):
    from src.screens.power_screen import BatteryScreen

    root = tmp_path / "power_supply"
    _make_battery(
        root / "BAT0",
        {
            "type": "Battery",
            "status": "Discharging",
            "capacity": "73",
            "voltage_now": "11500000",
            "current_now": "400000",
            "charge_now": "4000000",
            "charge_full": "8000000",
        },
    )
    screen = BatteryScreen(root=root)
    async with _Mounts(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        await pilot.pause()  # let the refresh timer tick
        body = str(screen.query_one("#bat-body", Static).render())
        assert "73%" in body
        assert "Discharging" in body


@pytest.mark.asyncio
async def test_battery_screen_no_battery(tmp_path):
    from src.screens.power_screen import BatteryScreen

    screen = BatteryScreen(root=tmp_path / "nope")
    async with _Mounts(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        await pilot.pause()
        body = str(screen.query_one("#bat-body", Static).render())
        assert "No battery" in body
        # Back button works.
        screen.query_one("#btn-back").press()
        await pilot.pause()
