# CyberDeckOS — ESP32 Input Device Settings (compat shim)

"""The canonical input-map schema now lives in the standalone ``cyberdeck_input``
package — the single source of truth shared with the ``cyberdeck-inputd`` daemon.

This module re-exports it so existing ``from ..services.input_settings import …``
call sites (and tests) keep working unchanged.
"""

from __future__ import annotations

from cyberdeck_input import (
    BUTTON_LABELS,
    BUTTON_ORDER,
    DEFAULT_BUTTONS,
    KEY_CHOICES,
    POT_MODES,
    InputDeviceConfig,
    InputSettingsStore,
    PotConfig,
    StickConfig,
    clean_key,
    resolve_input_map_path,
)

__all__ = [
    "BUTTON_LABELS",
    "BUTTON_ORDER",
    "DEFAULT_BUTTONS",
    "KEY_CHOICES",
    "POT_MODES",
    "InputDeviceConfig",
    "InputSettingsStore",
    "PotConfig",
    "StickConfig",
    "clean_key",
    "resolve_input_map_path",
]
