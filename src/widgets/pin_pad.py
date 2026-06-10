# CyberDeckOS — PinPad Widget

"""Numeric PIN entry pad for the login screen."""

from __future__ import annotations

from textual import events
from textual.app import ComposeResult
from textual.containers import Grid, Vertical
from textual.css.query import NoMatches
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Button, Static


class PinPad(Widget):
    """A touch-friendly numeric PIN entry pad.

    Arranged in a 3-column grid (1–9, 0, Backspace). Emits :class:`PinDigit`,
    :class:`PinCleared`, and :class:`PinSubmitted` messages as the user
    interacts. Automatically submits when the PIN reaches ``max_length``.
    """

    class PinDigit(Message):
        """Posted when a digit button is pressed.

        Attributes:
            digit: The digit character that was pressed.
        """

        def __init__(self, digit: str) -> None:
            self.digit = digit
            super().__init__()

    class PinCleared(Message):
        """Posted when backspace is pressed while the PIN is empty."""

    class PinSubmitted(Message):
        """Posted when the PIN is submitted.

        Attributes:
            value: The submitted PIN value.
        """

        def __init__(self, value: str) -> None:
            self.value = value
            super().__init__()

    value: reactive[str] = reactive("")
    max_length: int = 4

    DEFAULT_CSS = """
    PinPad {
        height: auto;
        width: 100%;
    }

    PinPad > Vertical {
        width: 100%;
        height: auto;
    }

    PinPad #pin-display {
        width: 100%;
        height: 1;
        content-align: center middle;
        text-style: bold;
        color: #ffb800;
    }

    /* Keys are 3 rows: round border (top+bottom) + one content row for the
       digit. The whole pad is then 1 (display) + 12 (grid) = 13 rows, so it
       fits the ILI9486 panel (≈20 rows under fbterm) without scrolling. */
    PinPad #pin-grid {
        width: 100%;
        height: auto;
        grid-size: 3 4;
        grid-columns: 1fr;
        grid-rows: 3 3 3 3;
        grid-gutter: 0 1;
    }

    /* High-contrast keys: bold amber digits on bordered keys (literal palette
       colours, not theme vars) so they read on glossy / low-quality displays.
       The explicit height + padding:0 are essential — the generated theme gives
       every Button a round border + padding:1, which is 4 rows of chrome and
       would squeeze the digit out of a shorter key entirely. */
    PinPad #pin-grid Button {
        width: 100%;
        height: 3;
        min-height: 3;
        padding: 0;
        content-align: center middle;
        text-style: bold;
        color: #ffb800;
        background: #232130;
        border: round #4a4660;
    }
    PinPad #pin-grid Button:focus {
        color: #1a1924;
        background: #00d4aa;
        border: round #ffb800;
        text-style: bold;
    }
    PinPad #pin-grid Button:hover {
        background: #2e2c3d;
    }
    """

    def __init__(
        self,
        max_length: int = 4,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        """Initialize the PinPad.

        Args:
            max_length: Maximum number of digits allowed.
            name: The name of the widget.
            id: The unique ID of the widget.
            classes: CSS classes for the widget.
            disabled: Whether the widget is disabled.
        """
        self.max_length = max_length
        super().__init__(name=name, id=id, classes=classes, disabled=disabled)

    def compose(self) -> ComposeResult:
        """Build the PIN display and button grid."""
        with Vertical():
            yield Static(self._render_display(), id="pin-display")
            with Grid(id="pin-grid"):
                for digit in ("1", "2", "3", "4", "5", "6", "7", "8", "9"):
                    yield Button(digit, id=f"btn-{digit}")
                yield Static("", id="spacer-bottom-left")
                yield Button("0", id="btn-0")
                yield Button("\u232b", id="btn-backspace")

    def watch_value(self) -> None:
        """Update the display when ``value`` changes."""
        try:
            display = self.query_one("#pin-display", Static)
        except NoMatches:
            # Not composed yet; compose() renders the initial display.
            return
        display.update(self._render_display())

    def _render_display(self) -> str:
        """Return the masked PIN display string.

        Returns:
            A string of filled and empty characters representing the current
            PIN entry state.
        """
        filled = "\u25cf"  # ●
        empty = "\u25cb"  # ○
        chars = [filled if i < len(self.value) else empty for i in range(self.max_length)]
        return " ".join(chars)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle digit and backspace button presses.

        Args:
            event: The button press event.
        """
        button_id = event.button.id
        if button_id is None:
            return

        if button_id == "btn-backspace":
            self._backspace()
        elif button_id.startswith("btn-"):
            self._append_digit(button_id.split("-", 1)[1])

    def on_key(self, event: events.Key) -> None:
        """Drive the pad from a physical keyboard (e.g. the Crowview Note).

        Digit keys enter a digit, backspace deletes one. Mirrors the on-screen
        buttons so the login flow is usable without a working pointer (a bare
        Linux VT delivers no xterm mouse events).

        Args:
            event: The key event.
        """
        if event.key == "backspace":
            self._backspace()
            event.stop()
        elif event.character is not None and event.character.isdigit():
            self._append_digit(event.character)
            event.stop()

    def _append_digit(self, digit: str) -> None:
        """Append a digit, emitting :class:`PinDigit` and auto-submitting at max."""
        if len(self.value) < self.max_length:
            self.post_message(self.PinDigit(digit))
            self.value += digit
            if len(self.value) == self.max_length:
                self.post_message(self.PinSubmitted(self.value))

    def _backspace(self) -> None:
        """Delete the last digit, or emit :class:`PinCleared` when empty."""
        if not self.value:
            self.post_message(self.PinCleared())
        else:
            self.value = self.value[:-1]
