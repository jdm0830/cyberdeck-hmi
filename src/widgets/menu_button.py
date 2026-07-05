# CyberDeckOS — Base Widgets

"""Reusable touch-friendly widgets for the menu system."""

from __future__ import annotations

import contextlib

from textual.app import RenderResult
from textual.css.query import NoMatches
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Button, Static


class MenuButton(Button):
    """Large tappable button optimised for resistive touchscreens.

    This subclass intentionally adds no behaviour over :class:`Button`. It
    exists purely so the theme TCSS can target ``MenuButton`` by type selector
    (giving menu buttons their min-height/padding/centred styling) without
    affecting every other :class:`Button` in the app. Do not "simplify" it away.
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

    Mount this as a child of a Screen or Container, call :meth:`push`,
    and it removes itself after ``dismiss_seconds``.
    """

    DEFAULT_CSS = """
    Toast {
        align: center bottom;
        width: 80%;
        height: auto;
        layer: overlay;
        margin: 1 2;
        background: $surface;
        border: round $border;
        padding: 1 2;
    }
    Toast.info { color: $text; }
    Toast.warning { color: $secondary; }
    Toast.error { color: $error; }
    """

    def __init__(
        self,
        message: str = "",
        severity: str = "info",
        dismiss_seconds: float = 2.0,
        **kwargs,
    ) -> None:
        super().__init__(**kwargs)
        self._message = message
        self._severity = severity
        self._dismiss_seconds = dismiss_seconds
        self.classes = f"{self._severity}"

    def compose(self):
        yield Static(self._message)

    def on_mount(self) -> None:
        self.set_timer(self._dismiss_seconds, self._safe_remove)

    def _safe_remove(self) -> None:
        if self.is_mounted:
            self.remove()

    @classmethod
    def push(
        cls,
        parent: Widget,
        message: str,
        severity: str = "info",
        dismiss_seconds: float = 2.0,
    ) -> None:
        """Mount a toast on *parent* and auto-remove it."""
        toast = cls(message=message, severity=severity, dismiss_seconds=dismiss_seconds)
        parent.mount(toast)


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
        color: $text-muted;
    }
    """

    def render(self) -> RenderResult:
        # Textual's render hook is render(), not _render(); the latter was never
        # called so the indicator displayed nothing.
        text = ""
        if self.show_up:
            text += "▲"
        if self.show_up and self.show_down:
            text += "  "
        if self.show_down:
            text += "▼"
        return text

    def watch_show_up(self) -> None:
        self.refresh()

    def watch_show_down(self) -> None:
        self.refresh()

    def update(self, *, show_up: bool, show_down: bool) -> None:
        """Update visibility of the arrows."""
        self.show_up = show_up
        self.show_down = show_down
        self.refresh()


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
        padding: $deck-pad-x;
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
        # NoMatches before compose() runs; the initial text is rendered there.
        with contextlib.suppress(NoMatches):
            self.query_one(Static).update(self._render_text())

    @property
    def text(self) -> str:
        """The rendered breadcrumb trail, e.g. ``Home > Tools`` (public API)."""
        return self._render_text()

    def _render_text(self) -> str:
        return self.separator.join(self.items)
