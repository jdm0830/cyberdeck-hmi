# CyberDeckOS — Clipboard Popup Menu

"""The long-press / right-click paste menu.

A small centred modal with two levels:

* **Level 1** — *Paste* (insert the most-recent copy at the cursor) · *History* ·
  *Cancel*.
* **History** — up to five most-recent entries (tap one to paste it) plus *More…*
  (opens the full :class:`ClipboardHistoryScreen`) and *Back*.

Both levels are built at compose time and toggled with ``display`` so there's no
async child churn. Paste inserts via :meth:`CyberDeckApp.paste_value`, which
targets the input that last held focus (the modal itself doesn't disturb it).
"""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Static

from ..copyable import KIND_ICON

_SHORT = 22  # truncate values shown on the small popup buttons


class ClipboardMenu(ModalScreen):
    """Two-level Paste / History popup."""

    BINDINGS = [("escape", "close", "Close")]

    DEFAULT_CSS = """
    ClipboardMenu { align: center middle; }
    ClipboardMenu > Vertical {
        background: $surface;
        border: round $border;
        padding: 1 2;
        width: 80%;
        max-width: 44;
        /* Definite height so the scroll region below has a reference to clamp
           against — otherwise five big buttons overflow the 320px panel. */
        height: 90%;
    }
    ClipboardMenu #clip-menu-title { height: auto; }
    /* Fills the space under the title and scrolls (swipe) when the entry list +
       More/Back exceed the panel. The inner groups must size to their content
       (auto) or the scroll viewport would clip them instead of scrolling. */
    ClipboardMenu #clip-scroll { height: 1fr; }
    ClipboardMenu #clip-root, ClipboardMenu #clip-hist { height: auto; }
    ClipboardMenu #clip-menu-title {
        content-align: center middle;
        text-style: bold;
        color: $text;
        height: auto;
        margin-bottom: $deck-gap;
    }
    ClipboardMenu Button {
        width: 100%;
        min-height: $deck-touch;
        margin-bottom: $deck-gap;
    }
    """

    @staticmethod
    def _short(value: str) -> str:
        return value if len(value) <= _SHORT else value[: _SHORT - 1] + "…"

    def _recent(self):
        clip = getattr(self.app, "deck_clipboard", None)
        return clip.recent() if clip is not None else []

    def compose(self) -> ComposeResult:
        clip = getattr(self.app, "deck_clipboard", None)
        current = clip.current if clip is not None else None
        recent = self._recent()
        with Vertical():
            yield Static("📋  Clipboard", id="clip-menu-title")
            with VerticalScroll(id="clip-scroll"):
                with Vertical(id="clip-root"):
                    paste_label = (
                        f"Paste  {self._short(current.value)}" if current else "Paste (empty)"
                    )
                    yield Button(paste_label, id="btn-paste", disabled=current is None)
                    yield Button("History ▸", id="btn-history", disabled=not recent)
                    yield Button("Cancel", id="btn-cancel")
                with Vertical(id="clip-hist"):
                    for i, entry in enumerate(recent):
                        icon = KIND_ICON.get(entry.kind, KIND_ICON["text"])
                        yield Button(f"{icon}  {self._short(entry.value)}", id=f"clip-r-{i}")
                    if not recent:
                        yield Static("[$text-muted]No copies yet.[/]", markup=True)
                    yield Button("More…", id="btn-more")
                    yield Button("Back", id="btn-hback")

    def on_mount(self) -> None:
        self.query_one("#clip-hist").display = False

    def _toggle(self, *, history: bool) -> None:
        self.query_one("#clip-root").display = not history
        self.query_one("#clip-hist").display = history

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-cancel":
            self.dismiss()
        elif bid == "btn-history":
            self._toggle(history=True)
        elif bid == "btn-hback":
            self._toggle(history=False)
        elif bid == "btn-paste":
            self._paste(self._current_value())
        elif bid == "btn-more":
            self.dismiss()
            self.app.call_after_refresh(self.app.push_screen, "clipboard")
        elif bid and bid.startswith("clip-r-"):
            recent = self._recent()
            idx = int(bid[len("clip-r-") :])
            if 0 <= idx < len(recent):
                self._paste(recent[idx].value)

    def _current_value(self) -> str | None:
        clip = getattr(self.app, "deck_clipboard", None)
        current = clip.current if clip is not None else None
        return current.value if current is not None else None

    def _paste(self, value: str | None) -> None:
        if value is not None:
            self.app.paste_value(value)
        self.dismiss()

    def action_close(self) -> None:
        self.dismiss()
