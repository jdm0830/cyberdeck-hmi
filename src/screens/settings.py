# CyberDeckOS — Settings Screen

"""Interactive editor for the ESP32-C3 (A5E) input controller.

Edits every remappable setting — the 7 buttons (A, B, joystick-click SW, and the
four Screen buttons), the analog stick (dpad), and the potentiometer — then
writes ``input-map.json`` in the exact shape ``cyberdeck-inputd.py`` expects and
hot-reloads. The firmware never changes; remapping is purely this file.

The serial port/baud are NOT edited here: the daemon takes them from
``$CYBERDECK_PORT`` / ``$CYBERDECK_BAUD`` (default ``/dev/ttyAS3`` @115200), so a
read-only info line shows them instead of writing them into the map.
"""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Static

from ..services.input_settings import (
    BUTTON_LABELS,
    BUTTON_ORDER,
    KEY_CHOICES,
    POT_MODES,
    InputSettingsStore,
)
from ..widgets.setting_row import CycleRow
from ._base import DeckScreen

_BOOLS = ["false", "true"]
# Stick centre/deadzone are ADC units (firmware analogReadResolution(10) → 0..1023).
_CENTERS = [str(x) for x in range(460, 581, 8)]
_DEADZONES = [str(x) for x in range(50, 451, 25)]
_REPEATS = ["60", "80", "100", "120", "160", "200", "300"]
_STEPS = ["8", "12", "16", "24", "32", "48", "64"]


class SettingsScreen(DeckScreen):
    """Touch-friendly editor that persists to ``input-map.json``."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    SettingsScreen {
        layout: vertical;
    }
    SettingsScreen #settings-header {
        height: auto;
        content-align: left middle;
        color: $text;
        background: $surface;
        padding: 0 1;
        border-bottom: solid $border;
    }
    SettingsScreen #settings-scroll {
        width: 100%;
        height: 1fr;
    }
    SettingsScreen .section {
        height: auto;
        color: $primary;
        text-style: bold;
        padding: 1 1 0 1;
    }
    SettingsScreen .info {
        height: auto;
        color: $text-muted;
        padding: 0 1;
    }
    SettingsScreen #settings-footer {
        height: auto;
        align: center middle;
        border-top: solid $border;
        padding: 0 1;
    }
    SettingsScreen #settings-footer Button {
        min-height: 3;
        margin: 0 1;
    }
    """

    def __init__(self, store: InputSettingsStore | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        self._store = store or InputSettingsStore()
        self.cfg = self._store.load()
        self._dirty = False

    def compose_content(self) -> ComposeResult:
        yield Static("⌨  Input Device — ESP32-C3 (A5E)", id="settings-header")
        with VerticalScroll(id="settings-scroll"):
            yield Static(
                "Link: /dev/ttyAS3 @ 115200 (set in cyberdeck-input.service)",
                classes="info",
            )

            yield Static("── Buttons ──", classes="section")
            for name in BUTTON_ORDER:
                yield CycleRow(
                    f"button:{name}",
                    BUTTON_LABELS[name],
                    KEY_CHOICES,
                    self.cfg.buttons[name],
                    id=f"row-button-{name}",
                )

            yield Static("── Stick (D-Pad) ──", classes="section")
            yield CycleRow("stick:up", "Up", KEY_CHOICES, self.cfg.stick.up)
            yield CycleRow("stick:down", "Down", KEY_CHOICES, self.cfg.stick.down)
            yield CycleRow("stick:left", "Left", KEY_CHOICES, self.cfg.stick.left)
            yield CycleRow("stick:right", "Right", KEY_CHOICES, self.cfg.stick.right)
            yield CycleRow("stick:invert_y", "Invert Y", _BOOLS, _b(self.cfg.stick.invert_y))
            yield CycleRow(
                "stick:deadzone", "Deadzone (adc)", _DEADZONES, str(self.cfg.stick.deadzone)
            )
            yield CycleRow("stick:center", "Center (adc)", _CENTERS, str(self.cfg.stick.center))
            yield CycleRow(
                "stick:repeat_ms", "Repeat (ms)", _REPEATS, str(self.cfg.stick.repeat_ms)
            )

            yield Static("── Potentiometer ──", classes="section")
            yield CycleRow("pot:mode", "Mode", POT_MODES, self.cfg.pot.mode)
            yield CycleRow("pot:step", "Step (adc)", _STEPS, str(self.cfg.pot.step))
            yield CycleRow("pot:up", "Twist + ", KEY_CHOICES, self.cfg.pot.up)
            yield CycleRow("pot:down", "Twist − ", KEY_CHOICES, self.cfg.pot.down)

        with Horizontal(id="settings-footer"):
            yield Button("Save", id="btn-save", variant="success")
            yield Button("Back", id="btn-back")

    def on_cycle_row_changed(self, event: CycleRow.Changed) -> None:
        """Apply a single row change to the working config."""
        self._dirty = True
        section, _, key = event.field.partition(":")
        value = event.value
        if section == "button":
            self.cfg.buttons[key] = value
        elif section == "stick":
            if key == "invert_y":
                self.cfg.stick.invert_y = value == "true"
            elif key in ("deadzone", "center", "repeat_ms"):
                setattr(self.cfg.stick, key, int(value))
            else:  # up/down/left/right
                setattr(self.cfg.stick, key, value)
        elif section == "pot":
            if key == "step":
                self.cfg.pot.step = int(value)
            else:  # mode/up/down
                setattr(self.cfg.pot, key, value)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-save":
            self._save()
        elif event.button.id == "btn-back":
            self.action_back()

    def _save(self) -> None:
        try:
            self._store.save(self.cfg)
        except OSError as exc:
            self.app.notify(f"Save failed: {exc}", severity="error")
            return
        self._dirty = False
        self.app.notify(f"Input map saved to {self._store.path}")

    def action_back(self) -> None:
        self.app.pop_screen()


def _b(value: bool) -> str:
    return "true" if value else "false"
