# CyberDeckOS — Theme Engine

"""Generate Textual CSS (TCSS) from YAML theme configuration."""

from __future__ import annotations

from .models import ThemeConfig


def generate_tcss(theme: ThemeConfig) -> str:
    """Generate a Textual CSS string from a ThemeConfig model.

    Args:
        theme: Validated theme configuration.

    Returns:
        A complete TCSS stylesheet string ready to be mounted by the App.
    """
    return f"""
/* CyberDeckOS — Generated Theme CSS */

Screen {{
    background: {theme.background};
    color: {theme.text};
}}

Static {{
    background: {theme.background};
    color: {theme.text};
}}

Label, RichLog {{
    background: {theme.background};
    color: {theme.text};
}}

Button {{
    background: {theme.surface};
    color: {theme.text};
    border: {theme.border_style} {theme.border};
    padding: {" ".join(map(str, theme.button.padding))};
}}

Button:hover {{
    background: {theme.primary};
    color: {theme.background};
}}

Button:focus {{
    background: {theme.primary};
    color: {theme.background};
    border: {theme.border_style} {theme.accent_cool};
}}

Button.-error {{
    background: {theme.error};
    color: {theme.background};
}}

Button.-error:hover {{
    background: {theme.defcon_red};
}}

Button.-error:focus {{
    background: {theme.error};
    color: {theme.background};
    border: {theme.border_style} {theme.defcon_red};
}}

MenuButton {{
    background: {theme.surface};
    color: {theme.text};
    border: {theme.border_style} {theme.border};
    height: auto;
    min-height: {theme.button.min_height};
    content-align: center middle;
    padding: {" ".join(map(str, theme.button.padding))};
}}

MenuButton:focus {{
    background: {theme.primary};
    color: {theme.background};
}}

.breadcrumb {{
    color: {theme.muted};
    text-style: bold;
}}

.brand {{
    color: {theme.accent_cool};
    text-style: bold;
}}

.version {{
    color: {theme.muted};
}}

.ascii-art {{
    color: {theme.accent_cool};
    text-style: bold;
}}

.modal {{
    align: center middle;
    background: {theme.background} 80%;
}}

/* On the slow SPI panel a scroll is a full, line-by-line repaint, so scrolling
   is suppressed in COMPACT mode: screens lay out to fit the ~40x60 fbterm grid
   and the touch bridge's swipe→wheel events become harmless no-ops. DeckScreen
   adds `-compact` only on small displays; a roomy display (e.g. the Crowview
   Note) keeps native scrolling + scrollbars. */
.-compact VerticalScroll, .-compact HorizontalScroll, .-compact ScrollableContainer {{
    overflow-x: hidden;
    overflow-y: hidden;
    scrollbar-size: 0 0;
}}

/* Compact Back button — small, borderless, tucked in the corner. Back is also
   the B button (Esc) and a left-swipe, so this stays out of the way. */
#btn-back {{
    width: auto;
    min-width: 0;
    height: 1;
    min-height: 1;
    border: none;
    padding: 0 1;
    margin: 0;
    color: {theme.muted};
    background: {theme.surface};
}}
#btn-back:focus, #btn-back:hover {{
    color: {theme.primary};
    text-style: bold;
}}
"""
