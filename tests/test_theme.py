"""Tests for src/theme.generate_tcss (TEST-05)."""

from src.models import ThemeConfig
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


def test_button_padding_is_token_driven():
    # Button padding is now the density-aware $deck-btn-pad layout token (compact
    # 3-row buttons on the panel, airier on a roomy display), not a theme literal.
    tcss = generate_tcss(ThemeConfig())
    assert "padding: $deck-btn-pad" in tcss


def test_button_padding_token_density_values():
    from src import layout

    assert layout.tokens(compact=True)["deck-btn-pad"] == "0 1"
    assert layout.tokens(compact=False)["deck-btn-pad"] == "1 2"


def test_custom_colors_propagate():
    tcss = generate_tcss(ThemeConfig(primary="#abcdef"))
    assert "#abcdef" in tcss
