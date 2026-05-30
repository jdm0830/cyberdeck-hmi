# CyberDeckOS — Base Widgets

"""Reusable touch-friendly widgets for the menu system."""

from __future__ import annotations

from textual.containers import Horizontal, Vertical
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Button, Static


class MenuButton(Button):
    """Large tappable button optimised for resistive touchscreens.

    Minimum height is 3 cells with centred text and generous horizontal padding.
    """

    def __init__(
        self,
        label: str = "",
        *,
        variant: str = "default",
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(
            label,
            variant=variant,
            name=name,
            id=id,
            classes=classes,
            disabled=disabled,
        )


class Toast(Widget):
    """A temporary flash message overlay that auto-dismisses.

    Attributes:
        message: The text to display.
        severity: One of ``info``, ``warning``, or ``error``.
        dismiss_seconds: Time before the toast disappears.
    """

    message: reactive[str] = reactive("")
    severity: reactive[str] = reactive("info")
    dismiss_seconds: int = 2

    DEFAULT_CSS = """
    Toast {
        align: center bottom;
        width: 80%;
        height: auto;
        layer: overlay;
        margin: 1 2;
    }
    Toast.info { color: $text; }
    Toast.warning { color: $secondary; }
    Toast.error { color: $error; }
    Toast > Static {
        content-align: center middle;
        height: auto;
        padding: 1 2;
    }
    """

    def __init__(
        self,
        message: str = "",
        severity: str = "info",
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes, disabled=disabled)
        self.message = message
        self.severity = severity

    def compose(self):
        yield Static(self.message)

    def on_mount(self) -> None:
        self.set_timer(self.dismiss_seconds, self.remove)


class ScrollIndicator(Widget):
    """Subtle up/down arrows shown when a container is scrollable.

    Attach listeners to a :class:`textual.widgets.ScrollView` or
    :class:`textual.containers.VerticalScroll` and call
    :meth:`update` when the scroll position changes.
    """

    show_up: reactive[bool] = reactive(False)
    show_down: reactive[bool] = reactive(False)

    DEFAULT_CSS = """
    ScrollIndicator {
        width: 100%;
        height: auto;
        content-align: center middle;
        color: $muted;
    }
    """

    def compose(self):
        yield Static("")

    def watch_show_up(self) -> None:
        self._render()

    def watch_show_down(self) -> None:
        self._render()

    def update(self, *, show_up: bool, show_down: bool) -> None:
        """Update visibility of the arrows."""
        self.show_up = show_up
        self.show_down = show_down

    def _render(self) -> None:
        text = ""
        if self.show_up:
            text += "▲"
        if self.show_up and self.show_down:
            text += "  "
        if self.show_down:
            text += "▼"
        self.query_one(Static).update(text)


class Breadcrumb(Widget):
    """Path trail display: ``Home > Tools > Network``.

    Accepts a list of labels and renders them with a separator.
    """

    items: reactive[list[str]] = reactive([])
    separator: str = " > "

    DEFAULT_CSS = """
    Breadcrumb {
        height: auto;
        content-align: left middle;
        padding: 0 1;
    }
    """

    def __init__(
        self,
        items: list[str] | None = None,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes, disabled=disabled)
        self.items = items or []

    def compose(self):
        yield Static(self._render_text())

    def watch_items(self) -> None:
        self.query_one(Static).update(self._render_text())

    def _render_text(self) -> str:
        return self.separator.join(self.items)
