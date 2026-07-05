# CyberDeckOS — On-Screen Keyboard

"""Overlay keyboard for resistive-touch password / text entry."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Button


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

    class ToggleLayout(Message):
        """Posted when the layout toggle button is pressed."""

    kbd_layout: reactive[str] = reactive("qwerty")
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
    _COMPACT = [
        ["q", "w", "e", "r", "t", "y", "u", "i", "o", "p"],
        ["a", "s", "d", "f", "g", "h", "j", "k", "l"],
    ]
    _SYMBOLS = [
        ["!", "@", "#", "$", "%", "^", "&", "*", "(", ")"],
        ["-", "_", "+", "=", "[", "]", "{", "}", ":", ";"],
        ["'", '"', ",", ".", "<", ">", "/", "?", "|", "\\"],
    ]

    DEFAULT_CSS = """
    OnScreenKeyboard {
        height: auto;
        width: 100%;
        background: $surface;
        border-top: solid $border;
        padding: $deck-pad-x;
    }
    OnScreenKeyboard .osk-row {
        width: 100%;
        height: auto;
        content-align: center middle;
    }
    OnScreenKeyboard Button {
        min-height: $deck-touch;
        content-align: center middle;
    }
    OnScreenKeyboard #osk-controls {
        height: auto;
        content-align: center middle;
    }
    """

    def __init__(
        self,
        layout: str = "qwerty",
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes, disabled=disabled)
        self.kbd_layout = layout

    def compose(self) -> ComposeResult:
        with Vertical(id="osk-rows"):
            yield from self._build_rows()
        with Horizontal(id="osk-controls"):
            yield Button("Shift", id="btn-shift", variant="primary")
            yield Button("123", id="btn-layout")
            yield Button("Backspace", id="btn-backspace")
            yield Button("Enter", id="btn-enter", variant="success")

    def _build_rows(self):
        """Yield fully-constructed Horizontal rows.

        Each row is built with ``Horizontal(*buttons)`` rather than the
        ``with Horizontal(): yield ...`` context-manager idiom so the rows can
        also be mounted outside a ``compose()`` context (see watch_layout),
        where the compose context manager is not active and would fail to wire
        the row's children.
        """
        for row in self._get_layout_rows():
            buttons = [
                # Encode the codepoint into the id: characters like '.', '-' or
                # '@' are not valid Textual identifiers and cannot be used raw.
                Button(ch.upper() if self.shift else ch, id=f"osk-key-{ord(ch)}")
                for ch in row
            ]
            yield Horizontal(*buttons, classes="osk-row")

    @staticmethod
    def _key_char(button_id: str) -> str:
        """Decode the character a key button represents from its id."""
        return chr(int(button_id[len("osk-key-") :]))

    def _get_layout_rows(self):
        if self.kbd_layout == "qwerty":
            return self._QWERTY
        elif self.kbd_layout == "numeric":
            return self._NUMERIC
        elif self.kbd_layout == "compact":
            return self._COMPACT
        elif self.kbd_layout == "symbols":
            return self._SYMBOLS
        return self._QWERTY

    def watch_kbd_layout(self) -> None:
        try:
            container = self.query_one("#osk-rows", Vertical)
        except NoMatches:
            # Not composed yet; compose() will build the initial layout.
            return
        container.remove_children()
        container.mount(*self._build_rows())
        self._sync_layout_button_label()

    def watch_shift(self) -> None:
        # Re-label all character keys without rebuilding rows
        for btn in self.query(".osk-row Button"):
            bid = btn.id
            if bid and bid.startswith("osk-key-"):
                ch = self._key_char(bid)
                btn.label = ch.upper() if self.shift else ch

    def _sync_layout_button_label(self) -> None:
        layout_btn = self.query_one("#btn-layout", Button)
        if self.kbd_layout == "qwerty":
            layout_btn.label = "123"
        elif self.kbd_layout == "numeric":
            layout_btn.label = "ABC"
        elif self.kbd_layout == "compact":
            layout_btn.label = "123"
        elif self.kbd_layout == "symbols":
            layout_btn.label = "abc"

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid is None:
            return
        if bid == "btn-shift":
            self.shift = not self.shift
        elif bid == "btn-layout":
            if self.kbd_layout == "qwerty":
                self.kbd_layout = "numeric"
            elif self.kbd_layout == "numeric":
                self.kbd_layout = "symbols"
            elif self.kbd_layout == "symbols":
                self.kbd_layout = "qwerty"
            elif self.kbd_layout == "compact":
                self.kbd_layout = "numeric"
            self.shift = False
            self.post_message(self.ToggleLayout())
        elif bid == "btn-backspace":
            self.post_message(self.Backspace())
        elif bid == "btn-enter":
            self.post_message(self.Enter())
        elif bid.startswith("osk-key-"):
            ch = self._key_char(bid)
            self.post_message(self.KeyPress(ch.upper() if self.shift else ch))
