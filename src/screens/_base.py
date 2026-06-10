# CyberDeckOS — Base Screen

"""Base screen that docks the global status bar above its content.

Subclasses implement ``compose_content()`` instead of ``compose()``; the status
bar (network · running jobs · clock) is added automatically at the top.
"""

from __future__ import annotations

from collections.abc import Iterable

from textual import events
from textual.app import ComposeResult
from textual.screen import Screen
from textual.widget import Widget

from ..widgets.status_bar import StatusBar


class DeckScreen(Screen):
    """A screen with the persistent top status bar.

    Flexes between two layout densities by terminal size: at/below either
    threshold the screen gets the ``-compact`` class (SPI-panel layout — no
    scrolling, tight rows); a roomier display drops it and regains native
    scrolling + wider grids. The thresholds bracket the ~60x20 SPI panel below
    and leave anything larger (e.g. the Crowview Note) roomy.
    """

    show_status_bar: bool = True
    COMPACT_MAX_WIDTH = 80
    COMPACT_MAX_HEIGHT = 28

    def compose(self) -> ComposeResult:
        if self.show_status_bar:
            yield StatusBar()
        yield from self.compose_content()

    def compose_content(self) -> Iterable[Widget]:
        """Yield the screen's own widgets (override this, not ``compose``)."""
        return iter(())

    def on_resize(self, event: events.Resize) -> None:
        """Pick the compact/roomy layout for the new size."""
        compact = (
            event.size.width <= self.COMPACT_MAX_WIDTH
            or event.size.height <= self.COMPACT_MAX_HEIGHT
        )
        self.set_class(compact, "-compact")
        self._on_density_change(compact)

    def _on_density_change(self, compact: bool) -> None:
        """Hook for subclasses to re-flow when density changes (default no-op)."""
