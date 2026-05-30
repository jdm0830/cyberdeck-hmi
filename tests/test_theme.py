"""Tests for src/theme.generate_tcss (TEST-05)."""

from src.models import ButtonConfig, ThemeConfig
from src.theme import generate_tcss


def test_contains_palette_colors():
    tcss = generate_tcss(ThemeConfig())
    assert "#00d4aa" in tcss  # primary
    assert "#1a1924" in tcss  # background
    assert "#cfc9e8" in tcss  # text


def test_contains_expected_selectors():
    tcss = generate_tcss(ThemeConfig())
    for selector in ("Screen", "Button", "MenuButton", "Button:focus"):
        assert selector in tcss


def test_border_style_none_renders():
    tcss = generate_tcss(ThemeConfig(border_style="none"))
    assert "border: none" in tcss


def test_button_padding_serialized():
    theme = ThemeConfig(button=ButtonConfig(padding=[0, 3]))
    tcss = generate_tcss(theme)
    assert "padding: 0 3" in tcss


def test_custom_colors_propagate():
    tcss = generate_tcss(ThemeConfig(primary="#abcdef"))
    assert "#abcdef" in tcss
