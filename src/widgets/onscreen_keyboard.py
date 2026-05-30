# CyberDeckOS — On-Screen Keyboard

"""Overlay keyboard for resistive-touch password / text entry."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Grid, Horizontal
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Button, Static


class OnScreenKeyboard(Widget):
    """Float-over keyboard with multiple layouts.

    Emits :class:`KeyPress`, :class:`Backspace`, and :class:`Enter` messages.
    """

    class KeyPress(Message):
        """Posted when a character key is pressed.

        Attributes:
            key: The character string (e.g. ``"a"``, ``"1"``).
        """

        def __init__(self, key: str) -> None:
            self.key = key
            super().__init__()

    class Backspace(Message):
        """Posted when the backspace key is pressed."""

    class Enter(Message):
        """Posted when the enter/return key is pressed."""

    layout: reactive[str] = reactive("qwerty")
    shift: reactive[bool] = reactive(False)

    _QWERTY = [
        ["q", "w", "e", "r", "t", "y", "u", "i", "o", "p"],
        ["a", "s", "d", "f", "g", "h", "j", "k", "l"],
        ["z", "x", "c", "v", "b", "n", "m"],
    ]
    _NUMERIC = [
        ["1", "2", "3"],
        ["4", "5", "6"],
        ["7", "8", "9"],
        [".", "0", "-"],
    ]

    DEFAULT_CSS = """
    OnScreenKeyboard {
        height: auto;
        width: 100%;
        background: $surface;
        border-top: solid $border;
        padding: 0 1;
    }
    OnScreenKeyboard Grid {
        grid-size: 10;
        grid-columns: 1fr;
        grid-rows: 3;
    }
    OnScreenKeyboard Button {
        min-height: 3;
        content-align: center middle;
    }
    OnScreenKeyboard #osk-controls {
        height: auto;
        content-align: center middle;
    }
    """

    def compose(self) -> ComposeResult:
        with Grid(id="osk-grid"):
            yield from self._build_keys()
        with Horizontal(id="osk-controls"):
            yield Button("Shift", id="btn-shift", variant="primary")
            yield Button("Backspace", id="btn-backspace")
            yield Button("Enter", id="btn-enter", variant="success")

    def _build_keys(self):
        rows = self._QWERTY if self.layout == "qwerty" else self._NUMERIC
        for row in rows:
            for ch in row:
                display = ch.upper() if self.shift else ch
                yield Button(display, id=f"osk-key-{ch}")

    def watch_layout(self) -> None:
        grid = self.query_one("#osk-grid", Grid)
        grid.remove_children()
        grid.mount(*list(self._build_keys()))

    def watch_shift(self) -> None:
        self.watch_layout()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid is None:
            return
        if bid == "btn-shift":
            self.shift = not self.shift
        elif bid == "btn-backspace":
            self.post_message(self.Backspace())
        elif bid == "btn-enter":
            self.post_message(self.Enter())
        elif bid.startswith("osk-key-"):
            ch = bid.split("-", 2)[2]
            self.post_message(self.KeyPress(ch.upper() if self.shift else ch))
