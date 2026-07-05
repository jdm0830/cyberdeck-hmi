"""Tests for the ESP32-C3 (A5E) input-device settings: models, persistence, UI.

The schema mirrors a5e-cyberdeck/input/host/input-map.json exactly so the
cyberdeck-inputd.py daemon hot-reloads what the TUI writes.
"""

from __future__ import annotations

import json

import pytest
from textual.app import App

from src.screens.menu import MenuScreen, default_main_menu
from src.screens.settings import SettingsScreen
from src.services.input_settings import (
    BUTTON_ORDER,
    DEFAULT_BUTTONS,
    InputDeviceConfig,
    InputSettingsStore,
    resolve_input_map_path,
)
from src.widgets.setting_row import CycleRow


class TestInputModel:
    def test_defaults_match_canonical_map(self):
        cfg = InputDeviceConfig()
        # 7 buttons, in btnbits bit0..bit6 order, default bindings.
        assert (
            list(cfg.buttons.keys())
            == BUTTON_ORDER
            == ["A", "B", "SW", "S1", "S2", "S3", "S4", "ENC_SW"]
        )
        assert cfg.buttons["A"] == "KEY_ENTER"
        assert cfg.buttons["B"] == "KEY_ESC"
        assert cfg.buttons["SW"] == "KEY_SPACE"
        assert cfg.buttons["S1"] == "KEY_F1"
        # Stick = dpad with ADC-unit centre/deadzone.
        assert cfg.stick.mode == "dpad"
        assert cfg.stick.center == 512
        assert cfg.stick.deadzone == 200
        assert (cfg.stick.up, cfg.stick.down) == ("KEY_UP", "KEY_DOWN")
        # Pot = wheel by default.
        assert cfg.pot.mode == "wheel"
        assert cfg.pot.up == "KEY_VOLUMEUP"

    def test_serialized_shape_matches_daemon(self):
        data = InputDeviceConfig().model_dump()
        assert set(data) == {"buttons", "stick", "pot"}
        assert set(data["stick"]) >= {
            "mode",
            "center",
            "deadzone",
            "repeat_ms",
            "invert_y",
            "up",
            "down",
            "left",
            "right",
        }
        assert set(data["pot"]) >= {"mode", "step", "up", "down"}

    def test_missing_buttons_are_filled(self):
        cfg = InputDeviceConfig.model_validate({"buttons": {"A": "KEY_TAB"}})
        assert cfg.buttons["A"] == "KEY_TAB"
        assert list(cfg.buttons.keys()) == BUTTON_ORDER
        assert cfg.buttons["B"] == DEFAULT_BUTTONS["B"]

    def test_invalid_button_falls_back_but_custom_key_preserved(self):
        cfg = InputDeviceConfig.model_validate({"buttons": {"A": "not a key", "B": "KEY_LEFTMETA"}})
        # Garbage resets to default; a valid-but-uncurated KEY_* is kept.
        assert cfg.buttons["A"] == DEFAULT_BUTTONS["A"]
        assert cfg.buttons["B"] == "KEY_LEFTMETA"

    def test_empty_button_is_unbound(self):
        cfg = InputDeviceConfig.model_validate({"buttons": {"A": ""}})
        assert cfg.buttons["A"] == ""

    def test_pot_mode_fallback_and_clamps(self):
        cfg = InputDeviceConfig.model_validate(
            {"pot": {"mode": "bogus", "step": 9999}, "stick": {"deadzone": 9999}}
        )
        assert cfg.pot.mode == "wheel"
        assert cfg.pot.step == 256
        assert cfg.stick.deadzone == 512


class TestInputStore:
    def test_round_trip(self, tmp_path):
        store = InputSettingsStore(path=tmp_path / "input-map.json")
        cfg = store.load()
        cfg.buttons["A"] = "KEY_TAB"
        cfg.stick.deadzone = 150
        cfg.pot.mode = "keys"
        store.save(cfg)
        reloaded = store.load()
        assert reloaded.buttons["A"] == "KEY_TAB"
        assert reloaded.stick.deadzone == 150
        assert reloaded.pot.mode == "keys"

    def test_saved_file_matches_daemon_shape(self, tmp_path):
        path = tmp_path / "input-map.json"
        store = InputSettingsStore(path=path)
        store.save(store.load())
        data = json.loads(path.read_text())
        assert "_comment" in data  # self-documenting, daemon ignores it
        assert set(data["buttons"]) == set(BUTTON_ORDER)
        assert data["stick"]["mode"] == "dpad"
        assert not path.with_suffix(".json.tmp").exists()  # atomic

    def test_corrupt_file_falls_back(self, tmp_path):
        path = tmp_path / "input-map.json"
        path.write_text("{not json", encoding="utf-8")
        cfg = InputSettingsStore(path=path).load()
        assert cfg.buttons["A"] == "KEY_ENTER"

    def test_resolve_path_env_override(self, tmp_path, monkeypatch):
        target = tmp_path / "custom.json"
        monkeypatch.setenv("CYBERDECK_INPUT_MAP", str(target))
        assert resolve_input_map_path() == target


class _Mounts(App):
    def __init__(self, screen) -> None:
        self._screen = screen
        super().__init__()

    def on_mount(self) -> None:
        self.push_screen(self._screen)


@pytest.mark.asyncio
async def test_settings_screen_edits_and_saves(tmp_path):
    store = InputSettingsStore(path=tmp_path / "input-map.json")
    app = _Mounts(SettingsScreen(store=store))
    async with app.run_test() as pilot:
        await pilot.pause()
        screen = app.screen
        for name in BUTTON_ORDER:
            assert screen.query_one(f"#row-button-{name}", CycleRow) is not None

        row_a = screen.query_one("#row-button-A", CycleRow)
        assert row_a.value == "KEY_ENTER"
        row_a.query_one("#row-next").press()
        await pilot.pause()
        assert screen.cfg.buttons["A"] != "KEY_ENTER"
        assert screen._dirty is True

        screen.query_one("#btn-save").press()
        await pilot.pause()
        saved = json.loads((tmp_path / "input-map.json").read_text())
        assert saved["buttons"]["A"] == screen.cfg.buttons["A"]


def test_default_main_menu_structure():
    items = default_main_menu()
    by_id = {i.id: i for i in items}
    # Root has Get Started, Explore, the Controls quick-access, Net Modes, Settings, Power.
    assert {"get-started", "explore", "controls", "netmodes", "settings", "power"} <= set(by_id)
    assert "notes" not in by_id
    assert by_id["get-started"].action == "screen:welcome"
    assert by_id["controls"].action == "screen:controls"
    # Settings submenu holds the config/system screens.
    settings = by_id["settings"]
    assert settings.type == "submenu"
    settings_ids = {c.id for c in settings.items}
    assert {
        "sysinfo",
        "battery",
        "display",
        "clock",
        "theme",
        "vpn",
        "jobs",
        "input",
    } <= settings_ids
    input_item = next(c for c in settings.items if c.id == "input")
    assert input_item.action == "screen:input"
    # Explore is a submenu of tool categories (incl. the new pentest+toolkit spread).
    explore = by_id["explore"]
    assert explore.type == "submenu"
    assert {c.id for c in explore.items} >= {"radio", "wifi", "net", "bt", "pentest", "hw", "games"}
    assert [c.id for c in by_id["power"].items] == ["reboot", "poweroff"]


@pytest.mark.asyncio
async def test_menu_settings_to_input_editor(tmp_path, monkeypatch):
    monkeypatch.setenv("CYBERDECK_INPUT_MAP", str(tmp_path / "input-map.json"))

    from src.models import Config

    cfg = Config()
    cfg.menu.items = default_main_menu()

    class _App(App):
        def on_mount(self) -> None:
            self.install_screen(SettingsScreen(), name="input")
            self.push_screen(MenuScreen(config=cfg))

    app = _App()
    async with app.run_test() as pilot:
        await pilot.pause()
        # Settings submenu -> Input Device -> the ESP32 editor screen.
        app.screen.query_one("#menu-btn-settings").press()
        await pilot.pause()
        assert app.screen.query_one("#menu-btn-input") is not None
        app.screen.query_one("#menu-btn-input").press()
        await pilot.pause()
        assert isinstance(app.screen, SettingsScreen)
        app.screen.query_one("#btn-back").press()
        await pilot.pause()
        assert isinstance(app.screen, MenuScreen)
