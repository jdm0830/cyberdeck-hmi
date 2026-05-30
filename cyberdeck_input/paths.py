# cyberdeck_input — path resolution

"""Locate ``input-map.json`` consistently across the TUI editor and the daemon."""

from __future__ import annotations

import os
from pathlib import Path

# Honoured by BOTH the TUI and cyberdeck-inputd so they always agree.
ENV_VAR = "CYBERDECK_INPUT_MAP"
SYSTEM_DIR = Path("/etc/cyberdeck")
SYSTEM_PATH = SYSTEM_DIR / "input-map.json"


def resolve_input_map_path() -> Path:
    """Resolve where ``input-map.json`` lives.

    Order: ``$CYBERDECK_INPUT_MAP`` → ``/etc/cyberdeck/input-map.json`` (the
    deployed path, when that dir exists) → ``~/.config/cyberdeck/input-map.json``
    (dev fallback).
    """
    if env := os.getenv(ENV_VAR):
        return Path(env)
    if SYSTEM_DIR.is_dir():
        return SYSTEM_PATH
    return Path.home() / ".config" / "cyberdeck" / "input-map.json"
