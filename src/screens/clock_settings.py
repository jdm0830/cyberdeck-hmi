# CyberDeckOS — Clock Settings

"""Set the status-bar clock: 12h/24h, manual timezone, seconds, date."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Static

from ..services.prefs import CLOCK_FORMATS, TIMEZONES, PrefsStore, format_clock
from ..widgets.setting_row import CycleRow
from ._base import DeckScreen

_BOOLS = ["off", "on"]


def _b(value: bool) -> str:
    return "on" if value else "off"


class ClockSettingsScreen(DeckScreen):
    """Edit clock preferences with a live preview."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    ClockSettingsScreen { layout: vertical; }
    ClockSettingsScreen #clk-header {
        height: auto;
        content-align: left middle;
        color: $text;
        background: $surface;
        padding: 0 1;
        border-bottom: solid $border;
    }
    ClockSettingsScreen #clk-preview {
        height: 3;
        content-align: center middle;
        color: $accent;
        text-style: bold;
    }
    ClockSettingsScreen #clk-scroll { width: 100%; height: 1fr; padding: 0 1; }
    ClockSettingsScreen #clk-footer {
        height: auto;
        align: center middle;
        border-top: solid $border;
    }
    ClockSettingsScreen #clk-footer Button { min-height: 3; margin: 0 1; }
    """

    def __init__(self, store: PrefsStore | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        self._store = store or PrefsStore()
        self.prefs = self._store.load()
        self._timer = None

    def compose_content(self) -> ComposeResult:
        yield Static("🕐  Clock", id="clk-header")
        yield Static(format_clock(self.prefs.clock), id="clk-preview")
        with VerticalScroll(id="clk-scroll"):
            yield CycleRow("clock:format", "Format", CLOCK_FORMATS, self.prefs.clock.format)
            yield CycleRow("clock:timezone", "Timezone", TIMEZONES, self.prefs.clock.timezone)
            yield CycleRow("clock:seconds", "Seconds", _BOOLS, _b(self.prefs.clock.show_seconds))
            yield CycleRow("clock:date", "Show date", _BOOLS, _b(self.prefs.clock.show_date))
        with Horizontal(id="clk-footer"):
            yield Button("Save", id="btn-save", variant="success")
            yield Button("Back", id="btn-back")

    def on_mount(self) -> None:
        self._timer = self.set_interval(1.0, self._update_preview)

    def on_unmount(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None

    def _update_preview(self) -> None:
        import contextlib

        from textual.css.query import NoMatches

        with contextlib.suppress(NoMatches):
            self.query_one("#clk-preview", Static).update(format_clock(self.prefs.clock))

    def on_cycle_row_changed(self, event: CycleRow.Changed) -> None:
        _, _, key = event.field.partition(":")
        if key == "format":
            self.prefs.clock.format = event.value
        elif key == "timezone":
            self.prefs.clock.timezone = event.value
        elif key == "seconds":
            self.prefs.clock.show_seconds = event.value == "on"
        elif key == "date":
            self.prefs.clock.show_date = event.value == "on"
        self._update_preview()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-save":
            self._save()
        elif event.button.id == "btn-back":
            self.action_back()

    def _save(self) -> None:
        try:
            self._store.save(self.prefs)
        except OSError as exc:
            self.app.notify(f"Save failed: {exc}", severity="error")
            return
        # Apply live so the status bar updates immediately.
        self.app.prefs = self.prefs
        self.app.notify("Clock settings saved")

    def action_back(self) -> None:
        self.app.pop_screen()
