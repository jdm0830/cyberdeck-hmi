# CyberDeck framebuffer HMI — YAML screen loader

"""Load a screen YAML into a fully resolved :class:`~src.fb.models.ScreenDef`.

``yaml.safe_load`` -> pydantic validation -> anchor resolution, so callers
always get regions with concrete pixel rects. JSON files load through the same
path (YAML is a superset).
"""

from __future__ import annotations

from pathlib import Path

import yaml

from src.fb.models import ScreenDef


def load_screen(path: str | Path) -> ScreenDef:
    """Parse, validate and resolve the screen definition at *path*."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: screen YAML must be a mapping")
    return ScreenDef.model_validate(data).resolve()
