# CyberDeckOS — Notes Screen

"""A scrollable scratchpad backed by ``notes.md``.

Reads the notes file into a scrollable Static. ``Edit`` hands the file to
``$EDITOR`` (default ``nano``) via a pushed :class:`TerminalScreen`; ``Refresh``
re-reads from disk; ``Back`` pops. The file/location is resolved and created by
:mod:`..services.notes`.
"""

from __future__ import annotations

import contextlib
import os
import shlex

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.css.query import NoMatches
from textual.widgets import Button, Static

from ..services.notes import ensure_parent, load_notes, notes_path
from ._base import DeckScreen
from .terminal import TerminalScreen


class NotesScreen(DeckScreen):
    """View the deck scratchpad; edit it in the user's terminal editor."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    NotesScreen { layout: vertical; }
    NotesScreen #notes-header {
        height: auto;
        content-align: left middle;
        color: $text;
        background: $surface;
        padding: 0 1;
        border-bottom: solid $border;
    }
    NotesScreen #notes-scroll { width: 100%; height: 1fr; padding: 0 1; }
    NotesScreen #notes-body { height: auto; }
    NotesScreen .path { height: auto; color: $text-muted; padding: 0 1; }
    NotesScreen #notes-footer {
        height: auto;
        align: center middle;
        border-top: solid $border;
    }
    NotesScreen #notes-footer Button { min-height: 3; margin: 0 1; }
    """

    def compose_content(self) -> ComposeResult:
        path = notes_path()
        yield Static("📝  Notes", id="notes-header")
        with VerticalScroll(id="notes-scroll"):
            yield Static(load_notes(path), id="notes-body", markup=False)
        yield Static(str(path), classes="path")
        with Horizontal(id="notes-footer"):
            yield Button("Edit", id="btn-edit", variant="primary")
            yield Button("Refresh", id="btn-refresh")
            yield Button("Back", id="btn-back")

    def _reload(self) -> None:
        with contextlib.suppress(NoMatches):
            self.query_one("#notes-body", Static).update(load_notes(notes_path()))

    def _edit(self) -> None:
        path = ensure_parent(notes_path())
        editor = os.getenv("EDITOR", "nano")
        inner = f"{editor} {shlex.quote(str(path))}"
        self.app.push_screen(TerminalScreen(command=f"bash -c {shlex.quote(inner)}"))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-edit":
            self._edit()
        elif event.button.id == "btn-refresh":
            self._reload()
            self.app.notify("Notes reloaded")
        elif event.button.id == "btn-back":
            self.action_back()

    def on_screen_resume(self) -> None:
        # Returning from the editor: pick up any changes written to disk.
        self._reload()

    def action_back(self) -> None:
        self.app.pop_screen()
