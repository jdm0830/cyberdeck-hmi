# CyberDeckOS — Layout Reference

"""The single source of truth for on-screen sizing.

Every component sizes itself from the ``$deck-*`` CSS variables emitted here
instead of hard-coding numbers, so the whole UI flexes from one place as the
target changes. The app injects these via :meth:`App.get_css_variables` and
re-emits them (``App.refresh_css``) when the terminal crosses the density
breakpoint, so controls re-flow to the panel automatically.

Two densities:

* **roomy** — a full display (e.g. the Crowview Note): wider value columns.
* **compact** — the small SPI panel (≈53x20 on the 2.8" ILI9341): tighter
  columns so rows still fit without truncation.

Metrics that don't depend on size (a text line is one cell tall; a finger needs
~3 rows to tap) are the same in both densities but still live here so there is
one number to change.
"""

from __future__ import annotations

# -- Panel reference ---------------------------------------------------------- #
# The physical target the UI is tuned for: the 2.8" ILI9341 at 320x240 renders a
# ~53x20 character grid under fbterm. Kept here so tools/tests share one number.
PANEL_COLS = 53
PANEL_ROWS = 20

# -- Density breakpoint -------------------------------------------------------- #
# At/below either threshold the UI uses the compact metrics. The bracket sits
# above the panel (so it is always compact) and below a roomy display like the
# Crowview Note.
COMPACT_MAX_WIDTH = 80
COMPACT_MAX_HEIGHT = 28


def is_compact(width: int, height: int) -> bool:
    """Whether a terminal of this size should use the compact metrics."""
    return width <= COMPACT_MAX_WIDTH or height <= COMPACT_MAX_HEIGHT


# -- Design tokens ------------------------------------------------------------- #
# CSS fragments injected as $deck-* variables. Reference them everywhere:
#   min-height: $deck-touch;   margin: 0 $deck-gap;   width: $deck-field;
# Density-invariant metrics.
_BASE: dict[str, str] = {
    "deck-touch": "3",  # min height of a tappable control (finger target)
    "deck-gap": "1",  # standard 1-cell gutter — use as `0 $deck-gap` etc.
    "deck-pad-x": "0 1",  # horizontal breathing room for text rows
    "deck-stepper": "5",  # +/- stepper button width
    "deck-btn-min": "8",  # minimum button width
    "deck-key": "7",  # PIN keypad key width
}
# Density-varying metrics:
#  - deck-field: the value column narrows on the panel so a label + value +
#    steppers row still fits ~53 columns without clipping.
#  - deck-btn-pad: EVERY bordered button (menu tiles + action buttons) loses its
#    vertical padding on the panel — a round border already costs 2 rows, so
#    padding:0 gives a compact 3-row button instead of an oversized 5-row one,
#    and the roomy display keeps the taller, airier look.
_ROOMY: dict[str, str] = {**_BASE, "deck-field": "20", "deck-btn-pad": "1 2"}
_COMPACT: dict[str, str] = {**_BASE, "deck-field": "14", "deck-btn-pad": "0 1"}


def tokens(compact: bool) -> dict[str, str]:
    """Return the $deck-* token map for the given density."""
    return dict(_COMPACT if compact else _ROOMY)
