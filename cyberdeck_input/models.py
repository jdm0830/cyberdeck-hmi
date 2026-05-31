# cyberdeck_input — schema

"""Canonical models + constants for the A5E ``input-map.json``.

This is the **single source of truth** shared by the cyberdeck-tui Settings
editor and the ``cyberdeck-inputd`` daemon, so the two can never drift.

Hardware: an **Elite-C (ATmega32U4) USB-HID joystick** over the A5E's USB-C port.
Linux sees a gamepad with 2 axes (X/Y, 0..1023, centre 512) and 10 buttons in
firmware order: ``A, B, SW (joystick click), S1, S2, S3, S4, ENC_SW (knob
click), ENC_CW, ENC_CCW`` — the last two are one-pulse-per-detent virtual
buttons for the rotary encoder (which replaced the old potentiometer). The
firmware is dumb; all remapping is host-side via this file (hot-reloaded on
save). (The earlier ESP32-C3-over-UART node is superseded.)

Constraints (from the daemon): button/stick/pot values are evdev key names
resolved via ``getattr(ecodes, name)`` — they MUST be real ``KEY_*`` names;
``""`` means unbound. ``stick`` centre/deadzone are in axis units (0..1023).
``pot`` is the **rotary encoder** mapping: ``mode`` is ``wheel`` (REL_WHEEL
scroll, one tick per detent), ``keys`` (up/down taps per detent), or off.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator

# Physical buttons in firmware HID order — must match the .ino BTN order and the
# daemon's mapping of the device's sorted button codes.
BUTTON_ORDER: list[str] = ["A", "B", "SW", "S1", "S2", "S3", "S4", "ENC_SW"]
BUTTON_LABELS: dict[str, str] = {
    "A": "A",
    "B": "B / Back",
    "SW": "Joystick Click",
    "S1": "Screen 1",
    "S2": "Screen 2",
    "S3": "Screen 3",
    "S4": "Screen 4",
    "ENC_SW": "Knob Click",
}

# Curated evdev key names for the editor's cycler. The daemon accepts ANY valid
# ecodes name; these are common ones plus media/brightness keys. "" = unbound.
KEY_CHOICES: list[str] = [
    "",  # unbound
    "KEY_ENTER",
    "KEY_ESC",
    "KEY_SPACE",
    "KEY_TAB",
    "KEY_BACKSPACE",
    "KEY_UP",
    "KEY_DOWN",
    "KEY_LEFT",
    "KEY_RIGHT",
    "KEY_PAGEUP",
    "KEY_PAGEDOWN",
    "KEY_HOME",
    "KEY_END",
    "KEY_F1",
    "KEY_F2",
    "KEY_F3",
    "KEY_F4",
    "KEY_VOLUMEUP",
    "KEY_VOLUMEDOWN",
    "KEY_MUTE",
    "KEY_BRIGHTNESSUP",
    "KEY_BRIGHTNESSDOWN",
    "KEY_LEFTCTRL",
    "KEY_LEFTALT",
    "KEY_LEFTMETA",
]

POT_MODES: list[str] = ["wheel", "keys", "off"]

# Defaults mirror a5e-cyberdeck/input/host/input-map.json exactly.
DEFAULT_BUTTONS: dict[str, str] = {
    "A": "KEY_ENTER",
    "B": "KEY_ESC",
    "SW": "KEY_SPACE",
    "S1": "KEY_F1",
    "S2": "KEY_F2",
    "S3": "KEY_F3",
    "S4": "KEY_F4",
    "ENC_SW": "KEY_TAB",
}

_KEY_RE = re.compile(r"^KEY_[A-Z0-9_]+$")


def clean_key(value: str, default: str = "") -> str:
    """Keep a valid evdev key name (or empty = unbound); else fall back."""
    if value == "" or _KEY_RE.match(value):
        return value
    return default


class StickConfig(BaseModel):
    """Analog stick → dpad. center/deadzone are ADC units (0..1023)."""

    mode: str = "dpad"
    center: int = 512
    deadzone: int = 200
    repeat_ms: int = 120
    invert_y: bool = False
    up: str = "KEY_UP"
    down: str = "KEY_DOWN"
    left: str = "KEY_LEFT"
    right: str = "KEY_RIGHT"

    @field_validator("center")
    @classmethod
    def _clamp_center(cls, v: int) -> int:
        return max(0, min(1023, v))

    @field_validator("deadzone")
    @classmethod
    def _clamp_deadzone(cls, v: int) -> int:
        return max(0, min(512, v))

    @field_validator("up", "down", "left", "right")
    @classmethod
    def _clean_dir(cls, v: str) -> str:
        return clean_key(v)


class PotConfig(BaseModel):
    """Potentiometer twist → scroll wheel or up/down key taps."""

    mode: str = "wheel"  # wheel | keys | off
    step: int = 24  # ADC units of travel per tick
    up: str = "KEY_VOLUMEUP"
    down: str = "KEY_VOLUMEDOWN"

    @field_validator("mode")
    @classmethod
    def _check_mode(cls, v: str) -> str:
        return v if v in POT_MODES else "wheel"

    @field_validator("step")
    @classmethod
    def _clamp_step(cls, v: int) -> int:
        return max(1, min(256, v))

    @field_validator("up", "down")
    @classmethod
    def _clean_keys(cls, v: str) -> str:
        return clean_key(v)


class InputDeviceConfig(BaseModel):
    """The editable ``input-map.json`` for the ESP32-C3 controller."""

    buttons: dict[str, str] = Field(default_factory=lambda: dict(DEFAULT_BUTTONS))
    stick: StickConfig = Field(default_factory=StickConfig)
    pot: PotConfig = Field(default_factory=PotConfig)

    @field_validator("buttons")
    @classmethod
    def _normalise_buttons(cls, v: dict[str, str]) -> dict[str, str]:
        # Every physical button present, canonical order, valid key name (or "").
        # A custom-but-valid KEY_* is preserved (don't clobber the user's map).
        return {
            name: clean_key(v.get(name, DEFAULT_BUTTONS[name]), DEFAULT_BUTTONS[name])
            for name in BUTTON_ORDER
        }
