# CyberDeckOS — Display Screen

"""Adjust display brightness (and show the backlight device) from the deck."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Static

from ..services.backlight import Backlight, discover
from ..widgets.setting_row import CycleRow
from ._base import DeckScreen

_LEVELS = [str(x) for x in range(10, 101, 10)]


def _nearest_level(pct: int) -> str:
    return min(_LEVELS, key=lambda s: abs(int(s) - pct))


class DisplayScreen(DeckScreen):
    """Brightness control backed by /sys/class/backlight."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    DisplayScreen { layout: vertical; }
    DisplayScreen #disp-header {
        height: auto;
        content-align: left middle;
        color: $text;
        background: $surface;
        padding: $deck-pad-x;
        border-bottom: solid $border;
    }
    DisplayScreen #disp-scroll { width: 100%; height: 1fr; padding: $deck-pad-x; }
    DisplayScreen .info { height: auto; color: $text-muted; padding: 1 0; }
    DisplayScreen .section { height: auto; color: $primary; text-style: bold; padding: 1 0 0 0; }
    DisplayScreen #disp-footer {
        height: auto;
        align: center middle;
        border-top: solid $border;
    }
    DisplayScreen #disp-footer Button { min-height: $deck-touch; margin: 0 $deck-gap; }
    """

    def __init__(self, backlight: Backlight | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        # Allow injection for tests; otherwise auto-discover.
        self._bl = backlight if backlight is not None else discover()

    def compose_content(self) -> ComposeResult:
        yield Static("🔆  Display", id="disp-header")
        with VerticalScroll(id="disp-scroll"):
            if self._bl is None:
                yield Static(
                    "No backlight device found under /sys/class/backlight.\n"
                    "(Expected on a dev machine; the deck's panel exposes one.)",
                    classes="info",
                )
            else:
                cur = self._bl.percent()
                yield Static(f"Device: {self._bl.name}", classes="info")
                yield Static("── Brightness ──", classes="section")
                yield CycleRow("brightness", "Level %", _LEVELS, _nearest_level(cur))
                if not self._bl.writable:
                    yield Static(
                        "⚠ brightness is read-only for this user — run the installer's "
                        "udev rule to grant write access.",
                        classes="info",
                    )
        with Horizontal(id="disp-footer", classes="deck-footer"):
            yield Button("Back", id="btn-back")

    def on_cycle_row_changed(self, event: CycleRow.Changed) -> None:
        if event.field != "brightness" or self._bl is None:
            return
        try:
            self._bl.set_percent(int(event.value))
        except (OSError, ValueError) as exc:
            self.app.notify(f"Couldn't set brightness: {exc}", severity="error")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-back":
            self.action_back()

    def action_back(self) -> None:
        self.app.pop_screen()
