# CyberDeckOS — Setting Row Widget

"""A touch-friendly settings row: ``Label  ‹  value  ›``.

Cycles through a fixed list of string choices via large ‹ / › buttons (sized
for resistive-touch). Emits :class:`CycleRow.Changed` with the field key and the
newly-selected value. Numeric and boolean settings are passed as pre-rendered
string choices so a single widget covers every field type.
"""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Button, Static


class CycleRow(Widget):
    """One settings line whose value cycles through ``choices``."""

    DEFAULT_CSS = """
    CycleRow {
        height: auto;
        width: 100%;
    }
    CycleRow Horizontal {
        height: auto;
        width: 100%;
    }
    CycleRow .row-label {
        width: 1fr;
        height: 1;
        content-align: left middle;
        color: $text;
        padding: $deck-pad-x;
    }
    CycleRow .row-value {
        width: $deck-field;
        height: 1;
        content-align: center middle;
        color: $secondary;
        text-style: bold;
    }
    /* Steppers are flat (class "-flat", see the theme): the border/padding is
       stripped there so the ‹ › glyph fills this 1-row cell. */
    CycleRow Button {
        min-width: $deck-stepper;
        min-height: 1;
        height: 1;
        width: $deck-stepper;
    }
    """

    index: reactive[int] = reactive(0)

    class Changed(Message):
        """Posted when the row's value changes.

        Attributes:
            field: The setting key this row edits (e.g. ``"button:A"``).
            value: The newly-selected choice string.
        """

        def __init__(self, field: str, value: str) -> None:
            self.field = field
            self.value = value
            super().__init__()

    def __init__(
        self,
        field: str,
        label: str,
        choices: list[str],
        value: str,
        *,
        id: str | None = None,
    ) -> None:
        super().__init__(id=id)
        self.field = field
        self.label = label
        self.choices = choices or [value]
        try:
            self._index = self.choices.index(value)
        except ValueError:
            self.choices = [value, *self.choices]
            self._index = 0

    @property
    def value(self) -> str:
        return self.choices[self._index]

    @property
    def display(self) -> str:
        """Human-facing rendering of the current value ('' shows as '—')."""
        return self.value if self.value != "" else "—"

    def compose(self) -> ComposeResult:
        with Horizontal():
            yield Static(self.label, classes="row-label")
            yield Button("‹", id="row-prev", classes="-flat")
            yield Static(self.display, classes="row-value", id="row-value")
            yield Button("›", id="row-next", classes="-flat")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "row-prev":
            self._index = (self._index - 1) % len(self.choices)
        elif event.button.id == "row-next":
            self._index = (self._index + 1) % len(self.choices)
        else:
            return
        self.query_one("#row-value", Static).update(self.display)
        self.post_message(self.Changed(self.field, self.value))
