# CyberDeck framebuffer HMI — line editor + on-screen keyboard

"""Edit one line of text on the panel — Bluetooth keyboard first, keys on glass second.

This is the deck's answer to a problem that made most of the toolkit useless on
glass: a tool's command came straight from its catalogue entry, so ``nmap`` ran
with no target and ``tcpdump`` on whatever interface the entry happened to name.
The runtime now shows this editor between the tool screen and the spawn, prefilled
with the command, and runs whatever the user leaves in the field.

**A paired keyboard is the expected way to type on this deck**, so the editor
opens in one of two shapes (:func:`field_metrics`):

- **Keyboard attached** — no key grid. The command gets the whole body, wrapped
  across as many monospace rows as fit, so a long pipeline is read in full
  instead of through a one-line slot.
- **No keyboard** — the on-screen keyboard, and the command line shrinks to the
  single row left above it. This is the compromise, not the design centre.

Either way a ``⌨`` button in the bottom bar toggles the keys, so a dead BT link
or a one-off symbol never strands anyone.

Three pieces, in the usual order of increasing coupling:

- :class:`LineEdit` is the buffer: text, a cursor, and the handful of edits a
  single line needs. No pixels, no screen — testable on its own.
- :data:`LAYERS` and :func:`build_editline` are the on-screen keyboard: an
  ordinary screen *dict* in the loader's shape, exactly like the Settings pages.
  That is the whole trick to it — because the keys are just regions with ``touch``
  actions, they are hit-tested, focus-ringed and D-pad navigable by the machinery
  that already exists. There is no "keyboard mode" in the runtime.
- The ``ed:`` action vocabulary the runtime dispatches (``ed:ch:<char>``,
  ``ed:bs``, ``ed:layer:<name>``, ``ed:keys``, ``ed:run``, …).

When the keys *are* up, every character is reachable: three layers cover all of
printable ASCII (see ``test_layers_cover_printable_ascii``), because a deck that
can't type ``|`` can't pipe.

Both input routes drive the same buffer and the same caret, so they compose —
type the host on the BT keyboard, tap a bracket on the panel.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.fb import layout
from src.fb.terminal import cell_size

SCREEN_ID = "editline"  # the runtime recognises its own editor by this id
FIELD_ID = "ed-field"  # the panel the command line sits on
CARET_ID = "ed-caret"
TEXT_ID = "ed-text"  # row regions are TEXT_ID-<n>; see row_id()
RUN_ID = "btn-run"
KEYS_ID = "btn-keys"

# --- geometry ---------------------------------------------------------------

FONT_SIZE = 12  # matches the terminal, so the line reads as the command it becomes
CELL_W, CELL_H = cell_size(FONT_SIZE)

FIELD_H = 30  # the one-row field left above the on-screen keyboard
FIELD_Y = layout.BODY_Y
TEXT_PAD = 6
TEXT_X = TEXT_PAD
FIELD_COLS = (layout.PANEL_W - 2 * TEXT_PAD) // CELL_W
CARET_W = 2


@dataclass(frozen=True)
class Field:
    """Where the command line lives and how much of it is visible."""

    y: int  # top of the surface the line sits on
    h: int  # its height
    top: int  # top of the first text row
    rows: int  # visible text rows


def field_metrics(keys: bool) -> Field:
    """The field's geometry with (*keys*) and without the on-screen keyboard.

    Without the keys the command owns the whole body — the point of hiding them.
    """
    if keys:
        return Field(FIELD_Y, FIELD_H, FIELD_Y + (FIELD_H - CELL_H) // 2, 1)
    height = layout.BOTTOMBAR_Y - layout.BODY_Y
    return Field(
        layout.BODY_Y,
        height,
        layout.BODY_Y + TEXT_PAD,
        max(1, (height - 2 * TEXT_PAD) // CELL_H),
    )


def row_id(index: int) -> str:
    """Region id of text row *index* (the field is one region per visible row)."""
    return f"{TEXT_ID}-{index}"


KEY_COLS = 10
KEY_GAP = 1
KEY_STEP = layout.PANEL_W // KEY_COLS
KEY_W = KEY_STEP - KEY_GAP
KEY_H = 27
KEY_ROW_STEP = KEY_H + KEY_GAP
KB_Y = FIELD_Y + FIELD_H + 2

# --- key layers -------------------------------------------------------------

DEFAULT_LAYER = "abc"
SHIFT_LAYER = "ABC"
SYM_LAYER = "sym"

# Four rows of ten on the letter layers; the symbol layer needs only three. Rows
# are laid out independently, so a short row is fine — it just centres.
LAYERS: dict[str, tuple[str, ...]] = {
    DEFAULT_LAYER: (
        "1234567890",
        "qwertyuiop",
        "asdfghjkl-",
        "zxcvbnm./_",
    ),
    SHIFT_LAYER: (
        "!@#$%^&*()",
        "QWERTYUIOP",
        "ASDFGHJKL:",
        "ZXCVBNM<>?",
    ),
    SYM_LAYER: (
        "+=[]{}()<>",
        "|\\/~`&*%$",
        "#@;:'\",.!?",
    ),
}

# The control row, in grid columns: (id, label, action, column span). The two
# layer keys relabel to "abc" while their own layer is up, so the way back to
# letters is always the key you came in on.
_CONTROLS: tuple[tuple[str, str, str, int], ...] = (
    ("shift", "⇧", f"ed:layer:{SHIFT_LAYER}", 2),
    ("sym", "SYM", f"ed:layer:{SYM_LAYER}", 2),
    ("space", "SPACE", "ed:sp", 3),
    ("left", "◀", "ed:left", 1),
    ("right", "▶", "ed:right", 1),
    ("bs", "⌫", "ed:bs", 1),
)


@dataclass
class LineEdit:
    """A single line of text and a cursor position within it.

    The cursor is an *insertion point* in ``0..len(text)`` — it may sit one past
    the last character, which is where typing normally happens.
    """

    text: str = ""
    cursor: int | None = None  # None -> end of the text

    def __post_init__(self) -> None:
        self.cursor = len(self.text) if self.cursor is None else self._clamp(self.cursor)

    def _clamp(self, value: int) -> int:
        return max(0, min(value, len(self.text)))

    def insert(self, chars: str) -> None:
        """Type *chars* at the cursor and step past them."""
        if not chars:
            return
        self.text = self.text[: self.cursor] + chars + self.text[self.cursor :]
        self.cursor += len(chars)

    def backspace(self) -> None:
        """Delete the character before the cursor (no-op at the start)."""
        if self.cursor == 0:
            return
        self.text = self.text[: self.cursor - 1] + self.text[self.cursor :]
        self.cursor -= 1

    def delete(self) -> None:
        """Delete the character under the cursor (no-op at the end)."""
        self.text = self.text[: self.cursor] + self.text[self.cursor + 1 :]

    def move(self, delta: int) -> None:
        self.cursor = self._clamp(self.cursor + delta)

    def home(self) -> None:
        self.cursor = 0

    def end(self) -> None:
        self.cursor = len(self.text)

    def window(self, cols: int) -> tuple[str, int]:
        """The slice visible in *cols* columns, and the cursor's column within it.

        Scrolls only far enough to keep the caret on screen, so a command longer
        than the panel is edited at its tail — which is where the arguments are.
        """
        if cols <= 0:
            return "", 0
        start = max(0, self.cursor - cols + 1)
        return self.text[start : start + cols], self.cursor - start

    def view(self, cols: int, rows: int) -> tuple[list[str], int, int]:
        """The visible lines and the caret's ``(row, col)`` within them.

        One row scrolls sideways (there is no room to do anything else beside the
        on-screen keyboard); more rows hard-wrap and scroll by whole lines, so a
        long command is read in full. Hard wrap rather than word wrap: a command
        line is exact characters, and the caret is placed by column.
        """
        if cols <= 0 or rows <= 0:
            return [""], 0, 0
        if rows == 1:
            text, col = self.window(cols)
            return [text], 0, col
        lines = [self.text[i : i + cols] for i in range(0, len(self.text), cols)] or [""]
        row, col = divmod(self.cursor, cols)
        if row >= len(lines):  # the caret sits just past a full final line
            lines.append("")
        start = max(0, row - rows + 1)
        return lines[start : start + rows], row - start, col


def field_view(line: LineEdit, keys: bool = True) -> tuple[list[str], int, int]:
    """What the field shows for *line*: its rows, and the caret's (x, y) in px."""
    field = field_metrics(keys)
    lines, row, col = line.view(FIELD_COLS, field.rows)
    return lines, TEXT_X + col * CELL_W, field.top + row * CELL_H


KEYS_W = 40  # the ⌨ toggle, between Back and RUN


def build_editline(
    title: str, line: LineEdit, layer: str = DEFAULT_LAYER, *, keys: bool = True
) -> dict[str, Any]:
    """The editor screen for *line*: command field, optional key grid, Back/⌨/RUN.

    ``Back`` (bottom-left, and the controller's B) abandons the edit; ``RUN``
    launches whatever is in the field. The runtime focuses RUN on entry, so a
    tool that needs no arguments is still one button press away. ``keys`` shows
    the on-screen keyboard — the runtime defaults it to *off* when a real
    keyboard is attached, and the ⌨ button flips it either way.
    """
    field = field_metrics(keys)
    lines, caret_x, caret_y = field_view(line, keys)
    run_x = layout.BACK_X + layout.BACK_W + layout.GAP + KEYS_W + layout.GAP
    regions: list[dict[str, Any]] = [
        {
            "id": FIELD_ID,
            # Full panel width on purpose: rows of this are repainted on every
            # keystroke, and a full-width blit is the one write shape that can't
            # flood the fbtft SPI path (see Runtime._blit_bands).
            "rect": [0, field.y, layout.PANEL_W, field.h],
            "z": 0,
            "fill": "surface",
        },
        {
            "id": CARET_ID,
            "rect": [caret_x, caret_y, CARET_W, CELL_H],
            "z": 1,
            "fill": "accent",
        },
        *_rows(lines, field),
        {
            "id": KEYS_ID,
            "rect": [
                layout.BACK_X + layout.BACK_W + layout.GAP,
                layout.BTN_Y,
                KEYS_W,
                layout.BTN_H,
            ],
            "z": layout.Z_BAR_ITEM,
            "fill": "accent" if keys else "surface",
            "text": {
                "value": "⌨",
                "color": "bg" if keys else "accent",
                "size": 15,
                "align": "center",
            },
            "touch": {"action": "ed:keys"},
        },
        {
            "id": RUN_ID,
            "rect": [run_x, layout.BTN_Y, layout.PANEL_W - run_x - layout.MARGIN, layout.BTN_H],
            "z": layout.Z_BAR_ITEM,
            "fill": "accent",
            "text": {"value": "RUN", "color": "bg", "size": 15, "align": "center"},
            "touch": {"action": "ed:run"},
        },
    ]
    if keys:
        regions.extend(_keys(layer))
    return {
        "id": SCREEN_ID,
        "background": "bg",
        "chrome": {"kind": "standard", "title": title, "accent": "accent"},
        "regions": regions,
    }


def _rows(lines: list[str], field: Field) -> list[dict[str, Any]]:
    """One text region per visible row — the unit the runtime repaints.

    Every row exists whether or not it currently holds text, so a keystroke can
    update it in place instead of rebuilding the screen.
    """
    return [
        {
            "id": row_id(index),
            "rect": [TEXT_X, field.top + index * CELL_H, layout.PANEL_W - 2 * TEXT_PAD, CELL_H],
            "z": 2,
            "text": {
                "value": lines[index] if index < len(lines) else "",
                "color": "text",
                "size": FONT_SIZE,
                "align": "left",
                "valign": "top",
                "mono": True,
            },
        }
        for index in range(field.rows)
    ]


def _keys(layer: str) -> list[dict[str, Any]]:
    """Every key region for *layer*: the character rows, then the control row."""
    rows = LAYERS.get(layer, LAYERS[DEFAULT_LAYER])
    out: list[dict[str, Any]] = []
    for r, row in enumerate(rows):
        # Short rows centre, so the symbol layer doesn't hang off to one side.
        left = (layout.PANEL_W - len(row) * KEY_STEP) // 2
        for c, char in enumerate(row):
            out.extend(
                _key(
                    f"k-{r}-{c}",
                    char,
                    left + c * KEY_STEP,
                    KB_Y + r * KEY_ROW_STEP,
                    KEY_W,
                    f"ed:ch:{char}",
                )
            )
    # The control row sits at a fixed height, so switching to the shorter symbol
    # layer doesn't slide space/backspace out from under the user's thumb.
    y = KB_Y + len(LAYERS[DEFAULT_LAYER]) * KEY_ROW_STEP
    x = 0
    for rid, label, action, span in _CONTROLS:
        width = span * KEY_STEP - KEY_GAP
        shown = DEFAULT_LAYER if action == f"ed:layer:{layer}" else label
        out.extend(_key(f"c-{rid}", shown, x, y, width, action, accent=True))
        x += span * KEY_STEP
    return out


def _key(
    rid: str, label: str, x: int, y: int, w: int, action: str, *, accent: bool = False
) -> list[dict[str, Any]]:
    """A key: a tappable tile plus its centred label (two regions, like a tile)."""
    return [
        {
            "id": rid,
            "rect": [x, y, w, KEY_H],
            "z": 0,
            "fill": "border" if accent else "surface",
            "touch": {"action": action},
        },
        {
            "id": f"{rid}-label",
            "rect": [x, y, w, KEY_H],
            "z": 1,
            "text": {
                "value": label,
                "color": "accent" if accent else "text",
                "size": 11 if len(label) > 1 else 14,
                "align": "center",
            },
        },
    ]
