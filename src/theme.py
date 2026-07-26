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

/* text-style: bold is REQUIRED on this fbterm panel — it renders ANSI green only
   in its bold form (ESC[1;32m); non-bold ESC[32m and the 256/bright/truecolor
   codes show grey/teal. So every text-bearing rule carries bold. */
Screen {{
    background: {theme.background};
    color: {theme.text};
    text-style: bold;
}}

Static {{
    background: {theme.background};
    color: {theme.text};
    text-style: bold;
}}

Label, RichLog {{
    background: {theme.background};
    color: {theme.text};
    text-style: bold;
}}

Button {{
    background: {theme.surface};
    color: {theme.text};
    text-style: bold;
    border: {theme.border_style} {theme.border};
    /* Compact on the panel (3-row buttons), airier on a roomy display. Special
       buttons (#btn-back, steppers, PIN keys) opt out with their own rules. */
    padding: $deck-btn-pad;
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

/* Flat button variant. The base Button rule above (app-level) forces a round
   border + padding on EVERY button and outranks any widget's own DEFAULT_CSS,
   so a fixed-size compact control (a stepper ‹ ›) has its glyph clipped away by
   chrome it can't remove. Opt in with class "-flat" to strip that chrome and
   let the glyph fill a small cell. Colour/hover/focus still come from the base
   rules, so a flat button still highlights on focus — just without a border. */
Button.-flat {{
    border: none;
    padding: 0;
    min-width: 0;
}}
Button.-flat:focus, Button.-flat:hover {{
    border: none;
}}

MenuButton {{
    width: 100%;
    background: {theme.surface};
    color: {theme.primary};
    border: {theme.border_style} {theme.border};
    height: auto;
    min-height: {theme.button.min_height};
    content-align: center middle;
    padding: $deck-btn-pad;
}}

MenuButton:focus {{
    background: {theme.primary};
    color: {theme.background};
}}

/* PIN keypad keys. This override MUST live in the theme (app-level CSS): the
   base `Button {{ padding: 1 2; border: round }}` rule above outranks the
   PinPad widget's own DEFAULT_CSS, so padding:0 has to be re-asserted here or a
   3-row key has no content row left and the digit is clipped to an empty box.
   High-contrast amber-on-dark so the digits read on the glossy SPI panel. */
PinPad #pin-grid Button {{
    padding: 0;
    border: round {theme.border};
    background: {theme.surface};
    color: {theme.accent_warm};
    content-align: center middle;
    text-style: bold;
}}

PinPad #pin-grid Button:focus {{
    color: {theme.background};
    background: {theme.accent_cool};
    border: round {theme.accent_warm};
    text-style: bold;
}}

PinPad #pin-grid Button:hover {{
    background: {theme.primary};
    color: {theme.background};
}}

/* Top status bar + menu breadcrumb/back bars. Coloured here with LITERAL theme
   hex + bold (like the menu) rather than $-vars: on the fbterm panel only bold
   ANSI colour renders, and literal hex is guaranteed to resolve to the theme
   where a $-var could fall back to Textual's default (grey). */
StatusBar {{
    background: {theme.surface};
    color: {theme.text};
    text-style: bold;
}}
StatusBar Static {{
    color: {theme.text};
    text-style: bold;
    link-color: {theme.text};
    link-style: bold;
    link-color-hover: {theme.accent_cool};
    link-style-hover: bold;
}}
MenuScreen #breadcrumb-bar {{
    color: {theme.text};
    text-style: bold;
}}
MenuScreen #back-bar {{
    color: {theme.text};
    text-style: bold;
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

/* Scrolling is native everywhere. (Earlier builds suppressed it in COMPACT mode
   because the panel was driven over the Radxa A5E's slow indirect link, where a
   scroll meant a full line-by-line repaint. On a direct TFT connection that cost
   is gone, so VerticalScroll keeps its default swipe→wheel scrolling + scrollbar
   and long screens no longer clip.) */

/* Compact Back button — small, borderless, tucked in the corner. Back is also
   the B button (Esc) and a left-swipe, so this stays out of the way. */
#btn-back {{
    width: auto;
    min-width: 0;
    height: 1;
    min-height: 1;
    border: none;
    padding: $deck-pad-x;
    margin: 0;
    color: {theme.muted};
    background: {theme.surface};
}}
#btn-back:focus, #btn-back:hover {{
    color: {theme.primary};
    text-style: bold;
}}

/* Get-all-in-section — a slim accent action tucked next to Back in an Explore
   category, to fetch every missing tool in that section at once. Individual
   tools still fetch on demand via their ·get badge. */
#btn-get-section {{
    width: auto;
    min-width: 0;
    height: 1;
    min-height: 1;
    border: none;
    padding: $deck-pad-x;
    margin: 0;
    color: {theme.accent_cool};
    background: {theme.surface};
    text-style: bold;
}}
#btn-get-section:focus, #btn-get-section:hover {{
    color: {theme.background};
    background: {theme.accent_cool};
}}

/* Bottom action bar. A footer row marked `deck-footer` becomes a slim strip in
   the bottom-right whose buttons take the borderless Back-button look — actions
   sit in the corner as compact accent words, not a slab of full-size buttons.
   #btn-back keeps its own muted style (id beats this class rule). */
.deck-footer {{
    align: right middle;
    height: auto;
    width: 100%;
}}
.deck-footer Button {{
    width: auto;
    min-width: 0;
    height: 1;
    min-height: 1;
    border: none;
    padding: $deck-pad-x;
    margin: 0 $deck-gap;
    background: {theme.surface};
    color: {theme.accent_cool};
    text-style: bold;
}}
.deck-footer Button:focus, .deck-footer Button:hover {{
    color: {theme.background};
    background: {theme.accent_cool};
}}
"""
