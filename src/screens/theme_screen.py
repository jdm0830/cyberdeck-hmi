# CyberDeckOS — Theme / Night-Mode Screen

"""Pick a colour palette and toggle night-mode, applied live.

Cycling a row mutates ``self.app.cfg.theme`` and calls ``app._apply_theme()`` so
the change is visible immediately; Save persists the choice to ``theme.json`` via
:class:`~src.services.theme_prefs.ThemeStore`. The orchestrator re-applies the
saved choice at boot. Degrades gracefully if the app exposes no ``cfg``.
"""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Static

from ..services.theme_prefs import PALETTE_NAMES, ThemeChoice, ThemeStore, apply_choice
from ..widgets.setting_row import CycleRow
from ._base import DeckScreen

_BOOLS = ["off", "on"]


def _b(value: bool) -> str:
    return "on" if value else "off"


class ThemeScreen(DeckScreen):
    """Live palette + night-mode switcher."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    ThemeScreen { layout: vertical; }
    ThemeScreen #thm-header {
        height: auto;
        content-align: left middle;
        color: $text;
        background: $surface;
        padding: $deck-pad-x;
        border-bottom: solid $border;
    }
    ThemeScreen #thm-scroll { width: 100%; height: 1fr; padding: $deck-pad-x; }
    ThemeScreen .info { height: auto; color: $text-muted; padding: 1 0; }
    ThemeScreen .preview {
        height: auto;
        color: $accent;
        text-style: bold;
        padding: 1 0 0 0;
    }
    ThemeScreen #thm-footer {
        height: auto;
        align: center middle;
        border-top: solid $border;
    }
    ThemeScreen #thm-footer Button { min-height: $deck-touch; margin: 0 $deck-gap; }
    """

    def __init__(self, store: ThemeStore | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        self._store = store or ThemeStore()
        self.choice: ThemeChoice = self._store.load()

    def compose_content(self) -> ComposeResult:
        yield Static("🎨  Theme", id="thm-header")
        with VerticalScroll(id="thm-scroll"):
            if getattr(self.app, "cfg", None) is None:
                yield Static(
                    "Theme isn't available yet — config hasn't loaded.\n"
                    "(Expected very early in boot.)",
                    classes="info",
                )
            else:
                yield CycleRow("theme:palette", "Palette", list(PALETTE_NAMES), self.choice.palette)
                yield CycleRow("theme:night", "Night mode", _BOOLS, _b(self.choice.night_mode))
                yield Static(
                    "Changes apply live. Press Save to keep them across reboots.",
                    classes="preview",
                )
        with Horizontal(id="thm-footer", classes="deck-footer"):
            yield Button("Save", id="btn-save", variant="success")
            yield Button("Back", id="btn-back")

    def _apply_live(self) -> None:
        """Re-apply the current choice onto app.cfg.theme and refresh the UI."""
        cfg = getattr(self.app, "cfg", None)
        if cfg is None or getattr(cfg, "theme", None) is None:
            return
        apply_choice(cfg.theme, self.choice)
        apply = getattr(self.app, "_apply_theme", None)
        if callable(apply):
            try:
                apply()
            except Exception as exc:  # noqa: BLE001 — never crash on a bad palette
                self.app.notify(f"Couldn't apply theme: {exc}", severity="error")

    def on_cycle_row_changed(self, event: CycleRow.Changed) -> None:
        _, _, key = event.field.partition(":")
        if key == "palette":
            self.choice.palette = event.value
        elif key == "night":
            self.choice.night_mode = event.value == "on"
        else:
            return
        self._apply_live()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-save":
            self._save()
        elif event.button.id == "btn-back":
            self.action_back()

    def _save(self) -> None:
        try:
            self._store.save(self.choice)
        except OSError as exc:
            self.app.notify(f"Save failed: {exc}", severity="error")
            return
        self.app.notify("Theme saved")

    def action_back(self) -> None:
        self.app.pop_screen()
