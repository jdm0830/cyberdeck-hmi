"""Tests for src/models — Pydantic configuration models."""

import pytest
from pydantic import ValidationError

from src.models import Config, MenuItem, ThemeConfig


class TestConfigDefaults:
    """Ensure default values are set correctly when instantiating Config()."""

    def test_config_has_meta(self):
        c = Config()
        assert isinstance(c.meta, dict)

    def test_config_default_name(self):
        c = Config(meta={"name": "CyberDeckOS"})
        assert c.meta["name"] == "CyberDeckOS"

    def test_boot_splash_defaults(self):
        c = Config()
        assert c.boot.splash.enabled is True
        assert c.boot.splash.duration_ms == 2000
        assert c.boot.splash.logo_text == "CyberDeckOS"

    def test_login_defaults(self):
        c = Config()
        assert c.login.enabled is True
        assert c.login.method == "pin"
        assert c.login.max_attempts == 3
        assert c.login.pin_length == 4

    def test_display_defaults(self):
        c = Config()
        assert c.display.resolution_width == 480
        assert c.display.resolution_height == 320
        assert c.display.orientation == "landscape"


class TestAliasPopulation:
    """LOGIC-04/05 regression: aliased fields must accept BOTH the YAML alias
    and the Python field name (populate_by_name)."""

    def test_display_by_field_name(self):
        from src.models import DisplayConfig

        d = DisplayConfig(resolution_width=800, resolution_height=600)
        assert (d.resolution_width, d.resolution_height) == (800, 600)

    def test_display_by_yaml_alias(self):
        from src.models import DisplayConfig

        d = DisplayConfig.model_validate({"width": 800, "height": 600})
        assert (d.resolution_width, d.resolution_height) == (800, 600)

    def test_keyboard_is_floating_by_field_name(self):
        from src.models import KeyboardConfig

        assert KeyboardConfig(is_floating=False).is_floating is False

    def test_keyboard_float_by_alias(self):
        from src.models import KeyboardConfig

        assert KeyboardConfig.model_validate({"float": False}).is_floating is False

    def test_global_by_field_name(self):
        c = Config(global_={"working_directory": "/srv"})
        assert c.global_.working_directory == "/srv"

    def test_global_by_alias(self):
        c = Config.model_validate({"global": {"working_directory": "/srv"}})
        assert c.global_.working_directory == "/srv"


class TestMenuDepthLimit:
    """NEW-18: pathologically deep menu trees are rejected at validation."""

    @staticmethod
    def _nest(levels: int) -> dict:
        node = {"id": "leaf", "label": "L", "type": "command"}
        for i in range(levels):
            node = {"id": f"s{i}", "label": "S", "type": "submenu", "items": [node]}
        return node

    def test_reasonable_depth_ok(self):
        MenuItem.model_validate(self._nest(8))

    def test_excessive_depth_rejected(self):
        with pytest.raises(ValidationError):
            MenuItem.model_validate(self._nest(25))


class TestMenuItem:
    """Test recursive menu item construction."""

    def test_simple_menu_item(self):
        item = MenuItem(id="off", label="Power Off", type="command")
        assert item.id == "off"
        assert item.type == "command"
        assert item.terminal is False

    def test_menu_item_with_defaults(self):
        item = MenuItem(id="x", label="X", type="submenu")
        assert item.icon == ""
        assert item.color == ""
        assert item.confirm is False
        assert item.confirm_message == "Are you sure?"

    def test_recursive_submenu(self):
        child = MenuItem(id="wifi", label="WiFi", type="command", exec="nmtui", terminal=True)
        parent = MenuItem(id="net", label="Network", type="submenu", items=[child])
        assert len(parent.items) == 1
        assert parent.items[0].id == "wifi"
        assert parent.items[0].terminal is True

    def test_deeply_nested_submenu(self):
        leaf = MenuItem(id="leaf", label="Leaf", type="command")
        level2 = MenuItem(id="l2", label="Level 2", type="submenu", items=[leaf])
        level1 = MenuItem(id="l1", label="Level 1", type="submenu", items=[level2])
        assert level1.items[0].items[0].label == "Leaf"


class TestThemeConfig:
    """Ensure theme model validates colours and options."""

    def test_default_colours(self):
        t = ThemeConfig()
        assert t.text == "#cfc9e8"
        assert t.primary == "#00d4aa"
        assert t.secondary == "#ffb800"
        assert t.background == "#1a1924"

    def test_border_style_literal(self):
        t = ThemeConfig(border_style="round")
        assert t.border_style == "round"

    def test_invalid_colour_passes_anyway(self):
        """Colours: Pydantic does not validate hex by default; we keep it lenient."""
        t = ThemeConfig(text="not-a-color")
        assert t.text == "not-a-color"


class TestConfigRepr:
    def test_repr_includes_name(self):
        c = Config(meta={"name": "MyDeck"})
        r = repr(c)
        assert "MyDeck" in r
