"""Contract tests for the standalone `cyberdeck_input` package.

Locks the default map to the canonical shape the cyberdeck-inputd daemon expects
(a5e-cyberdeck/input/host/input-map.json), so CI catches any schema drift even
without the sibling repo checked out.
"""

from __future__ import annotations

import cyberdeck_input as ci

# Exact canonical default (mirrors a5e-cyberdeck/input/host/input-map.json).
CANONICAL = {
    "buttons": {
        "A": "KEY_ENTER",
        "B": "KEY_ESC",
        "SW": "KEY_SPACE",
        "S1": "KEY_F1",
        "S2": "KEY_F2",
        "S3": "KEY_F3",
        "S4": "KEY_F4",
        "ENC_SW": "KEY_TAB",
    },
    "stick": {
        "mode": "dpad",
        "center": 512,
        "deadzone": 200,
        "repeat_ms": 120,
        "invert_y": False,
        "up": "KEY_UP",
        "down": "KEY_DOWN",
        "left": "KEY_LEFT",
        "right": "KEY_RIGHT",
    },
    "pot": {
        "mode": "wheel",
        "step": 24,
        "up": "KEY_VOLUMEUP",
        "down": "KEY_VOLUMEDOWN",
    },
}


def test_package_exports():
    for name in (
        "InputDeviceConfig",
        "InputSettingsStore",
        "resolve_input_map_path",
        "BUTTON_ORDER",
        "KEY_CHOICES",
    ):
        assert hasattr(ci, name)


def test_default_matches_canonical_daemon_map():
    assert ci.InputDeviceConfig().model_dump() == CANONICAL


def test_button_order_is_btnbits_order():
    assert ci.BUTTON_ORDER == ["A", "B", "SW", "S1", "S2", "S3", "S4", "ENC_SW"]


def test_unbound_and_custom_keys_preserved():
    cfg = ci.InputDeviceConfig.model_validate(
        {"buttons": {"A": "", "B": "KEY_LEFTMETA", "S1": "garbage"}}
    )
    assert cfg.buttons["A"] == ""  # unbound kept
    assert cfg.buttons["B"] == "KEY_LEFTMETA"  # valid custom key kept
    assert cfg.buttons["S1"] == "KEY_F1"  # garbage -> default
