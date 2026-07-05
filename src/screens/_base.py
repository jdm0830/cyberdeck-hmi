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

from .. import layout
from ..widgets.status_bar import StatusBar


class DeckScreen(Screen):
    """A screen with the persistent top status bar.

    Flexes between two layout densities by terminal size: at/below the
    breakpoint the screen gets the ``-compact`` class (SPI-panel layout — tight
    rows, narrower value columns); a roomier display drops it for wider grids.
    Scrolling is native in both. The breakpoint and every on-screen metric come
    from :mod:`src.layout`, the one reference the whole UI sizes from, so the
    panel and a larger display (e.g. the Crowview Note) stay in sync.
    """

    show_status_bar: bool = True

    def compose(self) -> ComposeResult:
        if self.show_status_bar:
            yield StatusBar()
        yield from self.compose_content()

    def compose_content(self) -> Iterable[Widget]:
        """Yield the screen's own widgets (override this, not ``compose``)."""
        return iter(())

    def on_resize(self, event: events.Resize) -> None:
        """Pick the compact/roomy layout for the new size."""
        compact = layout.is_compact(event.size.width, event.size.height)
        self.set_class(compact, "-compact")
        self._on_density_change(compact)

    def _on_density_change(self, compact: bool) -> None:
        """Hook for subclasses to re-flow when density changes (default no-op)."""
