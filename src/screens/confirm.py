# CyberDeckOS — Confirm Screen

"""Reusable yes/no confirmation modal."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Static


class ConfirmScreen(ModalScreen[bool]):
    """A modal confirmation dialog.

    Displays a title, message, and two large buttons: **Cancel** and **OK**.
    Returns ``True`` if OK is pressed, ``False`` if Cancel is pressed.
    Focus defaults to **Cancel** to prevent accidental destructive actions.
    """

    DEFAULT_CSS = """
    ConfirmScreen {
        align: center middle;
    }
    ConfirmScreen > Vertical {
        background: $surface;
        border: round $border;
        padding: 1 2;
        width: 80%;
        height: auto;
    }
    ConfirmScreen #confirm-title {
        content-align: center middle;
        text-style: bold;
        color: $text;
        height: auto;
    }
    ConfirmScreen #confirm-message {
        content-align: center middle;
        color: $text-muted;
        height: auto;
        margin: $deck-gap 0;
    }
    ConfirmScreen #confirm-buttons {
        height: auto;
        width: 100%;
        align: center middle;
    }
    ConfirmScreen Button {
        min-height: $deck-touch;
        width: 1fr;
        max-width: 20;
        margin: 0 $deck-gap;
    }
    """

    def __init__(
        self,
        title: str = "Confirm",
        message: str = "Are you sure?",
        **kwargs,
    ) -> None:
        self._title_text = title
        self._message_text = message
        super().__init__(**kwargs)

    @property
    def title_text(self) -> str:
        """The dialog title (public accessor for tests/consumers)."""
        return self._title_text

    @property
    def message_text(self) -> str:
        """The dialog message body."""
        return self._message_text

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(self._title_text, id="confirm-title")
            yield Static(self._message_text, id="confirm-message")
            with Horizontal(id="confirm-buttons"):
                yield Button("Cancel", id="btn-cancel", variant="default")
                yield Button("OK", id="btn-ok", variant="error")

    def on_mount(self) -> None:
        """Set focus to Cancel button to prevent accidental OK presses."""
        self.query_one("#btn-cancel", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Return True on OK, False on Cancel."""
        button_id = event.button.id
        if button_id == "btn-ok":
            self.dismiss(True)
        elif button_id == "btn-cancel":
            self.dismiss(False)
