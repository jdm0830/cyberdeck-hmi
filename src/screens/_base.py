# CyberDeckOS — Base Screen

"""Base screen that docks the global status bar above its content.

Subclasses implement ``compose_content()`` instead of ``compose()``; the status
bar (network · running jobs · clock) is added automatically at the top.
"""

from __future__ import annotations

from collections.abc import Iterable

from textual.app import ComposeResult
from textual.screen import Screen
from textual.widget import Widget

from ..widgets.status_bar import StatusBar


class DeckScreen(Screen):
    """A screen with the persistent top status bar."""

    show_status_bar: bool = True

    def compose(self) -> ComposeResult:
        if self.show_status_bar:
            yield StatusBar()
        yield from self.compose_content()

    def compose_content(self) -> Iterable[Widget]:
        """Yield the screen's own widgets (override this, not ``compose``)."""
        return iter(())
