"""Tests for system stats, backlight, the new screens, and full menu navigation."""

from __future__ import annotations

import pytest
from textual.app import App

from src.services import system_stats as stats
from src.services.backlight import Backlight, discover

# --------------------------------------------------------------------------- #
# system_stats parsers
# --------------------------------------------------------------------------- #


def test_parse_meminfo():
    mi = stats.parse_meminfo("MemTotal: 2000 kB\nMemAvailable: 500 kB\nMemFree: 100 kB\n")
    assert mi.total_kb == 2000
    assert mi.available_kb == 500
    assert mi.used_kb == 1500
    assert mi.percent == 75.0


def test_parse_meminfo_fallback_without_available():
    mi = stats.parse_meminfo("MemTotal: 1000 kB\nMemFree: 100 kB\nBuffers: 50 kB\nCached: 150 kB\n")
    assert mi.available_kb == 300  # free+buffers+cached


def test_cpu_percent_from_snapshots():
    prev = {"cpu": (100, 200), "cpu0": (50, 100)}
    cur = {"cpu": (150, 300), "cpu0": (60, 140)}
    pct = stats.cpu_percent_from(prev, cur)
    # cpu: dt=100, di=50 -> 50% busy
    assert pct["cpu"] == 50.0
    # cpu0: dt=40, di=10 -> 75% busy
    assert pct["cpu0"] == 75.0


def test_parse_stat_cpus_counts_lines():
    text = "cpu  1 2 3 4 5\ncpu0 1 2 3 4 5\ncpu1 1 2 3 4 5\nintr 99\n"
    cpus = stats.parse_stat_cpus(text)
    assert set(cpus) == {"cpu", "cpu0", "cpu1"}


def test_format_uptime():
    assert stats.format_uptime(90) == "1m 30s"
    assert stats.format_uptime(3700).startswith("1h")
    assert stats.format_uptime(90000).startswith("1d")


def test_cpu_model_prefers_devicetree():
    assert stats.cpu_model_from("model name : x86\n", "Radxa Cubie A5E") == "Radxa Cubie A5E"
    assert stats.cpu_model_from("Hardware\t: Allwinner\n", None) == "Allwinner"


def test_snapshot_runs_on_host():
    snap = stats.snapshot()
    assert snap.cores >= 1
    assert snap.mem.total_kb > 0


# --------------------------------------------------------------------------- #
# backlight
# --------------------------------------------------------------------------- #


def test_backlight_percent_and_set(tmp_path):
    dev = tmp_path / "bl0"
    dev.mkdir()
    (dev / "max_brightness").write_text("255")
    (dev / "brightness").write_text("128")
    bl = Backlight(dev)
    assert bl.percent() == 50
    bl.set_percent(100)
    assert bl.raw() == 255
    bl.set_percent(0)
    assert bl.raw() == 1  # never fully off


def test_backlight_discover_none(tmp_path):
    assert discover(root=tmp_path / "nope") is None


def test_backlight_discover_first(tmp_path):
    root = tmp_path / "backlight"
    (root / "panel0").mkdir(parents=True)
    (root / "panel0" / "brightness").write_text("10")
    (root / "panel0" / "max_brightness").write_text("100")
    assert discover(root=root).name == "panel0"


# --------------------------------------------------------------------------- #
# screens mount + full navigation
# --------------------------------------------------------------------------- #


class _Mounts(App):
    def __init__(self, screen) -> None:
        self._screen = screen
        super().__init__()

    def on_mount(self) -> None:
        self.push_screen(self._screen)


@pytest.mark.asyncio
async def test_welcome_and_sysinfo_mount():
    from src.screens.system_info import SystemInfoScreen
    from src.screens.welcome import WelcomeScreen

    for screen in (WelcomeScreen(), SystemInfoScreen()):
        async with _Mounts(screen).run_test(size=(60, 20)) as pilot:
            await pilot.pause()
            await pilot.pause()  # let the sysinfo timer tick once


@pytest.mark.asyncio
async def test_display_screen_with_fake_backlight(tmp_path):
    from src.screens.display import DisplayScreen
    from src.widgets.setting_row import CycleRow

    dev = tmp_path / "bl0"
    dev.mkdir()
    (dev / "max_brightness").write_text("100")
    (dev / "brightness").write_text("50")
    screen = DisplayScreen(backlight=Backlight(dev))
    async with _Mounts(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        row = screen.query_one(CycleRow)
        row.query_one("#row-next").press()  # bump brightness up a level
        await pilot.pause()
        assert (dev / "brightness").read_text() != "50"  # write happened


@pytest.mark.asyncio
async def test_full_menu_navigation(tmp_path, monkeypatch):
    """Boot the real app (login off) and walk the Flipper-style menu."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    monkeypatch.setenv("CYBERDECK_INPUT_MAP", str(tmp_path / "input-map.json"))

    cfg_path = tmp_path / "c.yaml"
    cfg_path.write_text("login:\n  enabled: false\nboot:\n  splash:\n    duration_ms: 30\n")

    from src.app import CyberDeckApp
    from src.screens.display import DisplayScreen
    from src.screens.menu import MenuScreen
    from src.screens.system_info import SystemInfoScreen
    from src.screens.welcome import WelcomeScreen

    app = CyberDeckApp(config_path=str(cfg_path), windowed=True)
    async with app.run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        await pilot.press("space")  # skip splash -> menu (login disabled)
        await pilot.pause()
        assert isinstance(app.screen, MenuScreen)
        assert {b.id for b in app.screen.query("#menu-grid Button")} >= {
            "menu-btn-get-started",
            "menu-btn-explore",
            "menu-btn-settings",
            "menu-btn-power",
        }

        # Get Started -> Welcome
        app.screen.query_one("#menu-btn-get-started").press()
        await pilot.pause()
        assert isinstance(app.screen, WelcomeScreen)
        app.screen.query_one("#btn-back").press()
        await pilot.pause()

        # Explore -> a tools category exists
        app.screen.query_one("#menu-btn-explore").press()
        await pilot.pause()
        assert app.screen.query_one("#menu-btn-radio") is not None
        app.screen.query_one("#btn-back").press()
        await pilot.pause()

        # Settings -> System Info, then back, then Display
        app.screen.query_one("#menu-btn-settings").press()
        await pilot.pause()
        app.screen.query_one("#menu-btn-sysinfo").press()
        await pilot.pause()
        assert isinstance(app.screen, SystemInfoScreen)
        app.screen.query_one("#btn-back").press()
        await pilot.pause()
        app.screen.query_one("#menu-btn-display").press()
        await pilot.pause()
        assert isinstance(app.screen, DisplayScreen)
