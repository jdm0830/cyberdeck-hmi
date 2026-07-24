# CyberDeck framebuffer HMI — YAML screen loader

"""Load a screen YAML into a fully resolved :class:`~src.fb.models.ScreenDef`.

``yaml.safe_load`` -> chrome expansion + token substitution
(:func:`src.fb.layout.apply`) -> pydantic validation -> anchor resolution, so
callers always get regions with concrete pixel rects and no magic numbers in
the YAML. JSON files load through the same path (YAML is a superset).
"""

from __future__ import annotations

from pathlib import Path

import yaml

from src.fb import layout
from src.fb.models import ScreenDef


def load_screen(path: str | Path) -> ScreenDef:
    """Parse, expand chrome, resolve tokens, validate and resolve anchors."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: screen YAML must be a mapping")
    data = layout.apply(data)
    return ScreenDef.model_validate(data).resolve()
