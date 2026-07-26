# CyberDeckOS — Clipboard History Screen

"""Full clipboard history: every retained copy, newest first.

Reached from the long-press popup's **More** button and the status-bar 📋 segment.
Tapping a row inserts that value at the focused input's cursor (or re-copies it if
nothing is focused — see :meth:`CyberDeckApp.paste_value`). Rows are clickable
markup in a single ``Static`` (not one widget each) — light on the slow SPI panel
and free of the async ``remove_children`` churn.
"""

from __future__ import annotations

import contextlib

from rich.markup import escape
from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.css.query import NoMatches
from textual.widgets import Button, Static

from ..copyable import KIND_ICON
from ._base import DeckScreen

_MAX_ROW = 40  # truncate long values for display (full value is still copied)


class ClipboardHistoryScreen(DeckScreen):
    """Scrollable list of every retained clipboard entry."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    ClipboardHistoryScreen { layout: vertical; }
    ClipboardHistoryScreen #clip-header {
        height: auto;
        content-align: left middle;
        color: $text;
        background: $surface;
        padding: $deck-pad-x;
        border-bottom: solid $border;
    }
    ClipboardHistoryScreen #clip-scroll { width: 100%; height: 1fr; padding: $deck-pad-x; }
    ClipboardHistoryScreen #clip-body { height: auto; }
    /* Each row is a tap link; keep them readable, not hyperlink-blue. */
    ClipboardHistoryScreen #clip-body {
        link-color: $text;
        link-style: none;
        link-color-hover: $accent;
        link-background-hover: $surface;
    }
    ClipboardHistoryScreen #clip-footer { height: auto; border-top: solid $border; }
    """

    def compose_content(self) -> ComposeResult:
        yield Static("📋  Clipboard", id="clip-header")
        with VerticalScroll(id="clip-scroll"):
            yield Static("", id="clip-body", markup=True)
        with Horizontal(id="clip-footer", classes="deck-footer"):
            yield Button("Clear", id="btn-clear")
            yield Button("Back", id="btn-back")

    def on_mount(self) -> None:
        self._reload()

    def _entries(self):
        clip = getattr(self.app, "deck_clipboard", None)
        return list(clip.entries) if clip is not None else []

    def _reload(self) -> None:
        with contextlib.suppress(NoMatches):
            self.query_one("#clip-body", Static).update(self._render_rows())

    def _render_rows(self) -> str:
        entries = self._entries()
        if not entries:
            return "[$text-muted]No copies yet — tap any value to copy it.[/]"
        lines = []
        for i, entry in enumerate(entries):
            icon = KIND_ICON.get(entry.kind, KIND_ICON["text"])
            value = entry.value
            shown = value if len(value) <= _MAX_ROW else value[: _MAX_ROW - 1] + "…"
            lines.append(f"[@click=screen.pick({i})]{icon}  {escape(shown)}[/]")
        return "\n".join(lines)

    def action_pick(self, index: int) -> None:
        """Paste the chosen entry at the cursor, then return to the prior screen."""
        entries = self._entries()
        if 0 <= index < len(entries):
            self.app.paste_value(entries[index].value)
            self.action_back()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-back":
            self.action_back()
        elif bid == "btn-clear":
            clip = getattr(self.app, "deck_clipboard", None)
            if clip is not None:
                clip.clear()
            self._reload()

    def action_back(self) -> None:
        self.app.pop_screen()
