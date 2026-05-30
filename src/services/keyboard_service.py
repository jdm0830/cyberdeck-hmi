# CyberDeckOS — Keyboard Service

"""Manages on-screen keyboard state and layout switching."""

from __future__ import annotations

from typing import Literal


class KeyboardService:
    """Tracks the current keyboard layout and visibility.

    Used by screens to toggle the on-screen keyboard without coupling
    directly to the widget internals.
    """

    def __init__(self) -> None:
        self._visible: bool = False
        self._layout: Literal["qwerty", "numeric", "compact"] = "qwerty"
        self._focused_widget_id: str | None = None

    @property
    def visible(self) -> bool:
        """Return whether the keyboard is currently displayed."""
        return self._visible

    @property
    def layout(self) -> str:
        """Return the active keyboard layout name."""
        return self._layout

    def show(self, layout: Literal["qwerty", "numeric", "compact"] = "qwerty") -> None:
        """Show the keyboard, optionally switching layout."""
        self._layout = layout
        self._visible = True

    def hide(self) -> None:
        """Hide the keyboard."""
        self._visible = False

    def toggle(self) -> None:
        """Toggle keyboard visibility."""
        self._visible = not self._visible

    def focus(self, widget_id: str | None) -> None:
        """Track which widget currently receives keyboard input."""
        self._focused_widget_id = widget_id

    def blur(self) -> None:
        """Clear keyboard focus."""
        self._focused_widget_id = None
