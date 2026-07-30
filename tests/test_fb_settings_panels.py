# Tests — fb HMI Settings sub-screens: builders, edit ops, persistence

from __future__ import annotations

from pathlib import Path

import pytest

from src.fb import layout, panels
from src.fb import settings_panels as sp
from src.fb.models import ScreenDef
from src.fb.paginate import page_count

PAGES = ("sysinfo", "display", "clock", "theme", "vpn", "jobs", "screensaver", "input")


@pytest.fixture(autouse=True)
def isolated_stores(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point every store this module writes at a temp dir (never the real config)."""
    monkeypatch.setenv("CYBERDECK_PREFS", str(tmp_path / "prefs.json"))
    monkeypatch.setenv("CYBERDECK_THEME", str(tmp_path / "theme.json"))
    monkeypatch.setenv("CYBERDECK_FB_COLORS", str(tmp_path / "fb-colors.json"))
    monkeypatch.setenv("CYBERDECK_INPUT_MAP", str(tmp_path / "input-map.json"))
    return tmp_path


def _resolve(built: dict) -> ScreenDef:
    """Run a built screen through the same pipeline the runtime uses."""
    return ScreenDef.model_validate(layout.apply(built)).resolve()


def _actions(screen: ScreenDef) -> list[str]:
    return [r.touch["action"] for r in screen.regions if r.touch]


# ── builders ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", PAGES)
def test_every_page_builds_and_resolves(name: str) -> None:
    screen = _resolve(sp.settings_screen(name))
    assert screen.id == name
    # chrome is present and every region ended up with a concrete rect
    assert any(r.id == "statusbar" for r in screen.regions)
    assert any(r.id == "btn-back" for r in screen.regions)
    assert all(r.rect is not None for r in screen.regions)


@pytest.mark.parametrize("name", PAGES)
def test_pages_stay_inside_the_body(name: str) -> None:
    """No body region may spill under the bottom bar (the Back button lives there)."""
    screen = _resolve(sp.settings_screen(name))
    body = [
        r
        for r in screen.regions
        if r.rect and r.rect[1] >= layout.BODY_Y and r.z < layout.Z_BOTTOMBAR
    ]
    assert body, "every page has body content"
    assert max(r.rect[1] + r.rect[3] for r in body) <= layout.BOTTOMBAR_Y


def test_unknown_page_is_not_ours() -> None:
    assert sp.settings_screen("nope") is None


def test_screen_source_delegates_settings_pages() -> None:
    """The Settings grid's screen:<name> actions resolve through panels."""
    assert panels.screen_source("clock") is not None
    assert panels.screen_source("input") is not None
    assert panels.screen_source("not-a-screen") is None


def test_settings_grid_entries_all_open_a_real_page() -> None:
    """Every tile on the Settings screen points at a page something can build."""
    from src.fb.loader import load_screen

    screen = load_screen(Path(__file__).parent.parent / "screens" / "settings.yaml")
    names = [item.action.split(":", 1)[1] for item in screen.items]
    assert all(item.action.startswith("screen:") for item in screen.items)
    assert all(panels.screen_source(name) is not None for name in names)


# ── clock ────────────────────────────────────────────────────────────────────


def test_clock_ops_cycle_and_persist() -> None:
    from src.services.prefs import PrefsStore

    sp.set_action("clock:format")
    assert PrefsStore().load().clock.format == "12h"
    sp.set_action("clock:format")
    assert PrefsStore().load().clock.format == "24h"  # wraps

    sp.set_action("clock:seconds")
    sp.set_action("clock:date")
    clock = PrefsStore().load().clock
    assert clock.show_seconds and clock.show_date

    sp.set_action("clock:tz")
    assert PrefsStore().load().clock.timezone == "UTC"  # next after "system"


def test_clock_page_shows_current_values() -> None:
    sp.set_action("clock:format")
    values = [r.text["value"] for r in _resolve(sp.clock_screen()).regions if r.text]
    assert "12h" in values


def test_unknown_op_returns_none() -> None:
    assert sp.set_action("clock:nope") is None
    assert sp.set_action("nosuchpage:thing") is None


# ── theme ────────────────────────────────────────────────────────────────────


def test_theme_palette_cycles_and_writes_both_stores() -> None:
    from src.fb.colors import ColorStore
    from src.services.theme_prefs import PALETTE_NAMES, ThemeStore

    sp.set_action("theme:palette")
    choice = ThemeStore().load()
    assert choice.palette == PALETTE_NAMES[1]

    colors = ColorStore().load()
    assert colors["accent"] == sp.fb_colors_for(choice)["accent"]
    assert colors["bg"].startswith("#")


def test_theme_night_swaps_accents() -> None:
    from src.services.theme_prefs import ThemeStore

    day = sp.fb_colors_for(ThemeStore().load())
    sp.set_action("theme:night")
    night = sp.fb_colors_for(ThemeStore().load())
    assert ThemeStore().load().night_mode is True
    assert (night["accent"], night["accent2"]) == (day["accent2"], day["accent"])


def test_fb_colors_cover_every_named_colour() -> None:
    from src.fb.colors import DEFAULT_COLORS
    from src.services.theme_prefs import ThemeChoice

    assert set(sp.fb_colors_for(ThemeChoice())) == set(DEFAULT_COLORS)


def test_unknown_palette_falls_back_to_default() -> None:
    from src.services.theme_prefs import DEFAULT_PALETTE, PALETTES, ThemeChoice

    choice = ThemeChoice.model_construct(palette="Nonexistent", night_mode=False)
    assert sp.fb_colors_for(choice)["bg"] == PALETTES[DEFAULT_PALETTE]["background"]


# ── display ──────────────────────────────────────────────────────────────────


class FakeBacklight:
    name = "fake-bl"
    writable = True

    def __init__(self, pct: int = 50) -> None:
        self.pct = pct

    def percent(self) -> int:
        return self.pct

    def set_percent(self, pct: int) -> None:
        self.pct = max(0, min(100, pct))


@pytest.fixture
def backlight(monkeypatch: pytest.MonkeyPatch) -> FakeBacklight:
    device = FakeBacklight()
    monkeypatch.setattr("src.services.backlight.discover", lambda *a, **k: device)
    return device


def test_display_steps_brightness(backlight: FakeBacklight) -> None:
    sp.set_action("display:up")
    assert backlight.pct == 50 + sp.BRIGHTNESS_STEP
    sp.set_action("display:down")
    sp.set_action("display:down")
    assert backlight.pct == 50 - sp.BRIGHTNESS_STEP


def test_display_clamps_at_the_ends(backlight: FakeBacklight) -> None:
    backlight.pct = 95
    sp.set_action("display:up")
    assert backlight.pct == 100
    backlight.pct = 5
    sp.set_action("display:down")
    assert backlight.pct == 0


def test_display_survives_a_readonly_backlight(monkeypatch: pytest.MonkeyPatch) -> None:
    class ReadOnly(FakeBacklight):
        writable = False

        def set_percent(self, pct: int) -> None:
            raise OSError("permission denied")

    monkeypatch.setattr("src.services.backlight.discover", lambda *a, **k: ReadOnly())
    assert sp.set_action("display:up") is not None  # the page still rebuilds


def test_display_without_a_device_shows_a_notice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.services.backlight.discover", lambda *a, **k: None)
    values = [r.text["value"] for r in _resolve(sp.display_screen()).regions if r.text]
    assert "No backlight device" in values


# ── screensaver ──────────────────────────────────────────────────────────────


def test_screensaver_ops_cycle_and_persist() -> None:
    from src.services.prefs import DIM_CHOICES, IDLE_CHOICES, SCREENSAVER_MODES, PrefsStore

    sp.set_action("saver:mode")
    assert PrefsStore().load().screensaver.mode == SCREENSAVER_MODES[1]
    sp.set_action("saver:idle")
    saver = PrefsStore().load().screensaver
    assert saver.idle_seconds == IDLE_CHOICES[(IDLE_CHOICES.index(120) + 1) % len(IDLE_CHOICES)]
    sp.set_action("saver:dim")
    assert (
        PrefsStore().load().screensaver.dim_percent
        == DIM_CHOICES[(DIM_CHOICES.index(10) + 1) % len(DIM_CHOICES)]
    )


def test_screensaver_off_hides_the_timings() -> None:
    from src.services.prefs import PrefsStore

    prefs = PrefsStore().load()
    prefs.screensaver.mode = "off"
    PrefsStore().save(prefs)
    values = [r.text["value"] for r in _resolve(sp.screensaver_screen()).regions if r.text]
    assert values.count("—") == 2  # idle + dim read as not-applicable
    assert not PrefsStore().load().screensaver.enabled


def test_boot_splash_ops_cycle_and_persist() -> None:
    from src.services.prefs import SCREENSAVER_MODES, SPLASH_SECONDS, PrefsStore

    sp.set_action("saver:boot")
    boot = PrefsStore().load().boot_splash
    assert boot.mode == _next(SCREENSAVER_MODES, "skull")
    sp.set_action("saver:bootsecs")
    assert PrefsStore().load().boot_splash.seconds == _next(SPLASH_SECONDS, 2.0)


def test_boot_splash_off_hides_its_duration() -> None:
    from src.services.prefs import PrefsStore

    prefs = PrefsStore().load()
    prefs.boot_splash.mode = "off"
    PrefsStore().save(prefs)
    screen = _resolve(sp.screensaver_screen())
    values = [r.text["value"] for r in screen.regions if r.text]
    assert values.count("—") == 1  # the splash duration only
    assert "set:saver:bootsecs" in _actions(screen)  # still tappable to re-enable


def test_the_screensaver_page_carries_both_concerns() -> None:
    """One renderer, one page — but every knob has to be reachable."""
    actions = _actions(_resolve(sp.screensaver_screen()))
    for op in ("mode", "idle", "dim", "boot", "bootsecs"):
        assert f"set:saver:{op}" in actions


def _next(choices: list, current) -> object:
    return choices[(choices.index(current) + 1) % len(choices)]


# ── vpn ──────────────────────────────────────────────────────────────────────


def test_vpn_up_down_are_terminal_commands() -> None:
    from src.services import vpn

    assert sp.set_command("vpn:up") == (vpn.UP_COMMAND, "tailscale up")
    assert sp.set_command("vpn:down") == (vpn.DOWN_COMMAND, "tailscale down")
    assert sp.set_command("clock:format") is None


def test_vpn_page_offers_connect_when_down(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.services import vpn

    monkeypatch.setattr(vpn, "is_installed", lambda: True)
    monkeypatch.setattr(
        vpn, "read_status", lambda *a, **k: vpn.VpnStatus(available=True, backend_state="Stopped")
    )
    actions = _actions(_resolve(sp.vpn_screen()))
    assert "set:vpn:up" in actions and "set:vpn:down" not in actions


def test_vpn_page_offers_disconnect_when_up(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.services import vpn

    monkeypatch.setattr(vpn, "is_installed", lambda: True)
    monkeypatch.setattr(
        vpn,
        "read_status",
        lambda *a, **k: vpn.VpnStatus(
            available=True, backend_state="Running", self_ip="100.0.0.1", hostname="deck"
        ),
    )
    screen = _resolve(sp.vpn_screen())
    assert "set:vpn:down" in _actions(screen)
    assert "100.0.0.1" in [r.text["value"] for r in screen.regions if r.text]


def test_vpn_page_without_tailscale(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.services import vpn

    monkeypatch.setattr(vpn, "is_installed", lambda: False)
    values = [r.text["value"] for r in _resolve(sp.vpn_screen()).regions if r.text]
    assert "tailscale not installed" in values


# ── jobs ─────────────────────────────────────────────────────────────────────


def test_jobs_lists_the_registry_and_kills(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.services.jobs import JobRegistry

    registry = JobRegistry()
    registry.register("nmap sweep", 4242)
    monkeypatch.setattr("src.services.jobs.registry", registry)
    monkeypatch.setattr(registry, "list", lambda: list(registry._jobs.values()))

    screen = _resolve(sp.jobs_screen())
    assert "set:jobs:kill:4242" in [item.action for item in screen.items]

    killed: list[int] = []
    monkeypatch.setattr(registry, "kill", lambda pid, *a: killed.append(pid) or True)
    sp.set_action("jobs:kill:4242")
    assert killed == [4242]


def test_jobs_empty_state(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.services.jobs import JobRegistry

    monkeypatch.setattr("src.services.jobs.registry", JobRegistry())
    values = [r.text["value"] for r in _resolve(sp.jobs_screen()).regions if r.text]
    assert "No background jobs" in values


def test_jobs_kill_ignores_a_junk_pid(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.services.jobs import JobRegistry

    monkeypatch.setattr("src.services.jobs.registry", JobRegistry())
    assert sp.set_action("jobs:kill:notapid") is None


# ── input map ────────────────────────────────────────────────────────────────


def test_input_page_lists_every_control() -> None:
    from src.services.input_settings import BUTTON_ORDER

    screen = _resolve(sp.input_screen())
    actions = [item.action for item in screen.items]
    assert all(f"set:input:button:{name}" in actions for name in BUTTON_ORDER)
    assert "set:input:stick:up" in actions
    assert "set:input:pot:mode" in actions
    assert page_count(screen) > 1  # more controls than fit one page


def test_input_button_cycles_and_saves() -> None:
    from src.services.input_settings import KEY_CHOICES, InputSettingsStore

    before = InputSettingsStore().load().buttons["A"]
    sp.set_action("input:button:A")
    after = InputSettingsStore().load().buttons["A"]
    assert after == KEY_CHOICES[(KEY_CHOICES.index(before) + 1) % len(KEY_CHOICES)]


def test_input_stick_and_pot_cycle() -> None:
    from src.services.input_settings import POT_MODES, InputSettingsStore

    sp.set_action("input:stick:invert_y")
    assert InputSettingsStore().load().stick.invert_y is True

    sp.set_action("input:stick:deadzone")
    assert InputSettingsStore().load().stick.deadzone in sp._DEADZONES

    sp.set_action("input:pot:mode")
    assert InputSettingsStore().load().pot.mode == POT_MODES[1]


def test_input_only_ever_writes_a_valid_map() -> None:
    """Cycling every control leaves a map the daemon's schema still accepts."""
    from src.services.input_settings import BUTTON_ORDER, InputDeviceConfig, InputSettingsStore

    for name in BUTTON_ORDER:
        sp.set_action(f"input:button:{name}")
    for field in ("up", "down", "left", "right", "center", "repeat_ms"):
        sp.set_action(f"input:stick:{field}")
    for field in ("mode", "up", "down", "step"):
        sp.set_action(f"input:pot:{field}")

    cfg = InputSettingsStore().load()
    assert cfg == InputDeviceConfig.model_validate(cfg.model_dump())
    assert set(cfg.buttons) == set(BUTTON_ORDER)


def test_input_unknown_control_is_ignored() -> None:
    assert sp.set_action("input:button:NOPE") is None
    assert sp.set_action("input:stick:sideways") is None


# ── sysinfo ──────────────────────────────────────────────────────────────────


def test_sysinfo_refresh_rebuilds() -> None:
    assert sp.set_action("sysinfo:refresh") is not None
    screen = _resolve(sp.sysinfo_screen())
    # the whole body is one refresh target (no per-row action to mis-tap)
    assert _actions(screen).count("set:sysinfo:refresh") == 1


def test_sysinfo_survives_unreadable_proc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "src.services.system_stats.snapshot", lambda: (_ for _ in ()).throw(OSError("nope"))
    )
    values = [r.text["value"] for r in _resolve(sp.sysinfo_screen()).regions if r.text]
    assert "Telemetry unavailable" in values


def test_display_page_offers_touch_calibration():
    """Calibration must be a user-reachable tool, not a hidden first-run step.

    Panels drift, screens get replaced, and a rushed first-run pass has to be
    redoable without knowing a systemctl incantation.
    """
    from src.fb.settings_panels import display_screen, set_command

    scr = display_screen()
    actions = [
        r["touch"]["action"] for r in scr["regions"] if isinstance(r.get("touch"), dict)
    ]
    assert "set:display:calibrate" in actions

    # It goes through systemd, not an in-process exec: the calibrator needs sole
    # ownership of /dev/fb0, which the HMI is currently holding.
    cmd = set_command("display:calibrate")
    assert cmd is not None
    assert "fb-calibrate" in cmd[0]


def test_display_page_reports_whether_touch_is_calibrated(monkeypatch):
    from src.fb.settings_panels import display_screen

    monkeypatch.setattr("os.path.exists", lambda p: False)
    values = " ".join(
        str(r.get("text", {}).get("value", "")) for r in display_screen()["regions"]
    )
    assert "NOT CALIBRATED" in values
