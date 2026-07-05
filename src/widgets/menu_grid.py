# CyberDeckOS — Menu Grid Widget

"""Responsive grid container that renders :class:`MenuButton` widgets."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Grid
from textual.css.query import NoMatches
from textual.reactive import reactive
from textual.widget import Widget

from ..models import MenuItem
from ..utils.paths import is_command_available
from ..widgets.menu_button import MenuButton


class MenuGrid(Widget):
    """A grid of :class:`MenuButton` items for the menu system.

    Automatically adjusts columns based on the ``columns`` property and
    emits ``MenuButton.Pressed`` events which the parent screen intercepts.
    Command items whose tool isn't installed are rendered disabled + greyed.
    """

    items: reactive[list[MenuItem]] = reactive([])
    columns: reactive[int] = reactive(2)

    DEFAULT_CSS = """
    MenuGrid {
        width: 100%;
        height: auto;
    }
    MenuGrid > Grid {
        width: 100%;
        height: auto;
        grid-size: 2;
        grid-columns: 1fr;
        grid-rows: auto;
        grid-gutter: 1;
    }
    MenuGrid MenuButton.unavailable {
        color: $text-muted;
        text-style: dim;
    }
    """

    @staticmethod
    def _make_button(item: MenuItem) -> MenuButton:
        """Build a MenuButton.

        A command tool that isn't installed stays **tappable** and gets a
        dimmed ``·get`` badge — selecting it offers to install just that tool
        (see :meth:`MenuScreen._offer_install`), rather than being greyed out.
        """
        icon = item.icon + " " if item.icon else ""
        available = item.type != "command" or is_command_available(item.exec or "")
        label = f"{icon}{item.label}" if available else f"{icon}{item.label}  ·get"
        btn = MenuButton(label, id=f"menu-btn-{item.id}")
        if item.type == "submenu":
            btn.add_class("submenu")
        if not available:
            btn.add_class("unavailable")  # dimmed to read as "not installed yet"
        return btn

    def __init__(
        self,
        items: list[MenuItem] | None = None,
        columns: int = 2,
        **kwargs,
    ) -> None:
        super().__init__(**kwargs)
        self.items = items or []
        self.columns = columns

    def compose(self) -> ComposeResult:
        grid = Grid()
        grid.styles.grid_size_columns = self.columns
        with grid:
            for item in self.items:
                yield self._make_button(item)

    def watch_items(self) -> None:
        """Rebuild the grid when items change."""
        try:
            grid = self.query_one(Grid)
        except NoMatches:
            # Not composed yet; compose() builds the initial grid.
            return
        grid.remove_children()
        # Re-assert the column count: remove_children() doesn't touch it, but
        # being explicit keeps the grid correct regardless of Textual internals.
        grid.styles.grid_size_columns = self.columns
        for item in self.items:
            grid.mount(self._make_button(item))

    def watch_columns(self) -> None:
        """Update grid column count."""
        try:
            grid = self.query_one(Grid)
        except NoMatches:
            return
        grid.styles.grid_size_columns = self.columns
