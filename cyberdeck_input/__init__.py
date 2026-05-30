"""cyberdeck_input — shared schema + store for the A5E ESP32-C3 input controller.

Single source of truth for ``input-map.json``, imported by both the cyberdeck-tui
Settings editor and the ``cyberdeck-inputd`` daemon. Depends only on pydantic, so
the daemon can install it without pulling the TUI's UI stack.
"""

from __future__ import annotations

from .models import (
    BUTTON_LABELS,
    BUTTON_ORDER,
    DEFAULT_BUTTONS,
    KEY_CHOICES,
    POT_MODES,
    InputDeviceConfig,
    PotConfig,
    StickConfig,
    clean_key,
)
from .paths import ENV_VAR, SYSTEM_PATH, resolve_input_map_path
from .store import InputSettingsStore

__version__ = "1.0.0"

__all__ = [
    "BUTTON_LABELS",
    "BUTTON_ORDER",
    "DEFAULT_BUTTONS",
    "KEY_CHOICES",
    "POT_MODES",
    "InputDeviceConfig",
    "PotConfig",
    "StickConfig",
    "clean_key",
    "ENV_VAR",
    "SYSTEM_PATH",
    "resolve_input_map_path",
    "InputSettingsStore",
]
