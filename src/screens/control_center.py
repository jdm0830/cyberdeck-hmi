# CyberDeckOS — Control Center Screen

"""Phone-style quick-toggle panel: Wi-Fi, Bluetooth, airplane, brightness,
volume, and a display-rotation note.

Each control reflects current state best-effort and runs a guarded command on
change. Every backing tool (``rfkill``, ``amixer``/``wpctl``,
``/sys/class/backlight``) is optional — on a dev box with none of them the
screen still mounts and simply notes what is unavailable.
"""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Static

from ..services import quick_controls as qc
from ..services.backlight import Backlight, discover
from ..widgets.setting_row import CycleRow
from ._base import DeckScreen

_BOOLS = ["off", "on"]
_BRIGHT_STEP = 10


def _onoff(blocked: bool | None) -> str:
    """rfkill blocked flag -> CycleRow value. Unknown defaults to 'off'."""
    if blocked is None:
        return "off"
    return "off" if blocked else "on"


class ControlCenterScreen(DeckScreen):
    """A grid of quick toggles backed by optional system tools."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    ControlCenterScreen { layout: vertical; }
    ControlCenterScreen #cc-header {
        height: auto;
        content-align: left middle;
        color: $text;
        background: $surface;
        padding: $deck-pad-x;
        border-bottom: solid $border;
    }
    ControlCenterScreen #cc-scroll { width: 100%; height: 1fr; padding: $deck-pad-x; }
    ControlCenterScreen .info { height: auto; color: $text-muted; padding: 1 0; }
    ControlCenterScreen .section { height: auto; color: $primary; text-style: bold; padding: 1 0 0 0; }
    ControlCenterScreen #cc-bright-row {
        height: $deck-touch;
        width: 100%;
    }
    ControlCenterScreen #cc-bright-label {
        width: 1fr;
        height: $deck-touch;
        content-align: left middle;
        color: $text;
        padding: $deck-pad-x;
    }
    ControlCenterScreen #cc-bright-val {
        width: 12;
        height: $deck-touch;
        content-align: center middle;
        color: $secondary;
        text-style: bold;
    }
    ControlCenterScreen #cc-bright-row Button { min-width: $deck-stepper; width: $deck-stepper; min-height: $deck-touch; }
    ControlCenterScreen #cc-vol-row {
        height: $deck-touch;
        width: 100%;
    }
    ControlCenterScreen #cc-vol-label {
        width: 1fr;
        height: $deck-touch;
        content-align: left middle;
        color: $text;
        padding: $deck-pad-x;
    }
    ControlCenterScreen #cc-vol-val {
        width: 12;
        height: $deck-touch;
        content-align: center middle;
        color: $secondary;
        text-style: bold;
    }
    ControlCenterScreen #cc-vol-row Button { min-width: $deck-stepper; width: $deck-stepper; min-height: $deck-touch; }
    ControlCenterScreen #cc-footer {
        height: auto;
        align: center middle;
        border-top: solid $border;
    }
    ControlCenterScreen #cc-footer Button { min-height: $deck-touch; margin: 0 $deck-gap; }
    """

    def __init__(self, backlight: Backlight | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        # Injectable for tests; otherwise auto-discover.
        self._bl = backlight if backlight is not None else discover()
        self._states: dict[str, bool | None] = {"wifi": None, "bluetooth": None}

    def compose_content(self) -> ComposeResult:
        self._states = qc.radio_states()
        air = qc.airplane_engaged(self._states)
        has_rfkill = any(v is not None for v in self._states.values())

        yield Static("🎛  Controls", id="cc-header")
        with VerticalScroll(id="cc-scroll"):
            yield Static("── Radios ──", classes="section")
            if not has_rfkill:
                yield Static(
                    "rfkill not available — radio toggles will report unavailable.",
                    classes="info",
                )
            yield CycleRow("wifi", "Wi-Fi", _BOOLS, _onoff(self._states.get("wifi")))
            yield CycleRow("bluetooth", "Bluetooth", _BOOLS, _onoff(self._states.get("bluetooth")))
            yield CycleRow("airplane", "Airplane", _BOOLS, "on" if air else "off")

            yield Static("── Display ──", classes="section")
            if self._bl is None:
                yield Static(
                    "No backlight under /sys/class/backlight (expected on dev).",
                    classes="info",
                )
            else:
                with Horizontal(id="cc-bright-row"):
                    yield Static("Brightness", id="cc-bright-label")
                    yield Button("‹", id="cc-bright-down", classes="-flat")
                    yield Static(self._bright_text(), id="cc-bright-val")
                    yield Button("›", id="cc-bright-up", classes="-flat")
                if not self._bl.writable:
                    yield Static("⚠ backlight is read-only for this user.", classes="info")
            yield Static(
                "Rotate: display rotation is config-level (set in boot config); no live toggle.",
                classes="info",
            )

            yield Static("── Audio ──", classes="section")
            if qc.volume_backend() is None:
                yield Static(
                    "No volume backend (amixer/wpctl) — volume unavailable.",
                    classes="info",
                )
            else:
                with Horizontal(id="cc-vol-row"):
                    yield Static("Volume", id="cc-vol-label")
                    yield Button("‹", id="cc-vol-down", classes="-flat")
                    yield Static(self._vol_text(), id="cc-vol-val")
                    yield Button("›", id="cc-vol-up", classes="-flat")

        with Horizontal(id="cc-footer", classes="deck-footer"):
            yield Button("Back", id="btn-back")

    # ----------------------------------------------------------------- #
    # rendering helpers
    # ----------------------------------------------------------------- #

    def _bright_text(self) -> str:
        if self._bl is None:
            return "—"
        return f"{self._bl.percent()}%"

    def _vol_text(self) -> str:
        vol = qc.get_volume()
        return "—" if vol is None else f"{vol}%"

    def _refresh_bright(self) -> None:
        import contextlib

        from textual.css.query import NoMatches

        with contextlib.suppress(NoMatches):
            self.query_one("#cc-bright-val", Static).update(self._bright_text())

    def _refresh_vol(self) -> None:
        import contextlib

        from textual.css.query import NoMatches

        with contextlib.suppress(NoMatches):
            self.query_one("#cc-vol-val", Static).update(self._vol_text())

    # ----------------------------------------------------------------- #
    # events
    # ----------------------------------------------------------------- #

    def on_cycle_row_changed(self, event: CycleRow.Changed) -> None:
        want_on = event.value == "on"
        field = event.field
        if field == "airplane":
            ok = qc.set_airplane(want_on)
        elif field in ("wifi", "bluetooth"):
            ok = qc.set_radio(field, on=want_on)
        else:
            return
        if not ok:
            self.app.notify(f"Couldn't change {field} (tool unavailable).", severity="warning")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-back":
            self.action_back()
        elif bid in ("cc-bright-up", "cc-bright-down") and self._bl is not None:
            self._adjust_brightness(up=bid == "cc-bright-up")
        elif bid in ("cc-vol-up", "cc-vol-down"):
            self._adjust_volume(up=bid == "cc-vol-up")

    def _adjust_brightness(self, *, up: bool) -> None:
        if self._bl is None:
            return
        cur = self._bl.percent()
        target = cur + _BRIGHT_STEP if up else cur - _BRIGHT_STEP
        target = max(0, min(100, target))
        try:
            self._bl.set_percent(target)
        except (OSError, ValueError) as exc:
            self.app.notify(f"Couldn't set brightness: {exc}", severity="error")
            return
        self._refresh_bright()

    def _adjust_volume(self, *, up: bool) -> None:
        cur = qc.get_volume()
        if cur is None:
            self.app.notify("Volume unavailable.", severity="warning")
            return
        target = max(0, min(100, cur + (_BRIGHT_STEP if up else -_BRIGHT_STEP)))
        if not qc.set_volume(target):
            self.app.notify("Couldn't set volume.", severity="warning")
            return
        self._refresh_vol()

    def action_back(self) -> None:
        self.app.pop_screen()
