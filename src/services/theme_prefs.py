# CyberDeckOS — Theme Preferences

"""Persisted theme/night-mode choice + the palette presets that drive it.

A self-contained little store (separate from ``prefs.py``) that records which
named palette the user picked and whether night-mode is on. Loaded at boot by
the orchestrator, which applies it onto ``app.cfg.theme`` then calls
``app._apply_theme()``. The Theme screen applies the same way, live.

Each preset is a partial set of :class:`~src.models.ThemeConfig` field overrides
(only the colour fields that differ from the default). ``apply_palette`` mutates
a live ThemeConfig in place; ``apply_night`` swaps primary/secondary for a cooler
night look. Both are pure given the inputs so they unit-test trivially.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, field_validator

logger = logging.getLogger(__name__)

# Palette presets: name -> overrides applied onto the base ThemeConfig.
# Only colour-ish fields are touched so the rest of the theme is preserved.
PALETTES: dict[str, dict[str, str]] = {
    "Duotone Dark": {
        "primary": "#00d4aa",
        "secondary": "#ffb800",
        "background": "#1a1924",
        "surface": "#232130",
        "text": "#cfc9e8",
        "muted": "#6c6782",
        "border": "#2e2c3d",
        "accent_warm": "#ffb800",
        "accent_cool": "#00d4aa",
    },
    "Amber Mono": {
        "primary": "#ffb000",
        "secondary": "#ff7b00",
        "background": "#140d00",
        "surface": "#241800",
        "text": "#ffcf6b",
        "muted": "#8a6a1f",
        "border": "#3a2a00",
        "accent_warm": "#ff7b00",
        "accent_cool": "#ffb000",
    },
    "Matrix Green": {
        "primary": "#00ff66",
        "secondary": "#00b347",
        "background": "#001209",
        "surface": "#022012",
        "text": "#9dffbf",
        "muted": "#2f7a4d",
        "border": "#003a1c",
        "accent_warm": "#00b347",
        "accent_cool": "#00ff66",
    },
    "Night": {
        "primary": "#5b7cff",
        "secondary": "#9a6bff",
        "background": "#05060f",
        "surface": "#0d1022",
        "text": "#b9c2e8",
        "muted": "#4b5278",
        "border": "#1a1f3a",
        "accent_warm": "#9a6bff",
        "accent_cool": "#5b7cff",
    },
}

PALETTE_NAMES: list[str] = list(PALETTES)
DEFAULT_PALETTE = "Duotone Dark"


def apply_palette(theme: Any, name: str) -> bool:
    """Apply the named palette's overrides onto *theme* in place.

    Returns ``True`` if a known palette was applied, ``False`` otherwise.
    *theme* is any object with the ThemeConfig colour attributes (mutated via
    ``setattr``); unknown attrs are skipped defensively.
    """
    overrides = PALETTES.get(name)
    if overrides is None:
        return False
    for field, value in overrides.items():
        if hasattr(theme, field):
            setattr(theme, field, value)
    return True


def apply_night(theme: Any) -> None:
    """Swap primary/secondary (and their accents) for a cooler night look."""
    primary = getattr(theme, "primary", None)
    secondary = getattr(theme, "secondary", None)
    if primary is not None and secondary is not None:
        theme.primary, theme.secondary = secondary, primary
    warm = getattr(theme, "accent_warm", None)
    cool = getattr(theme, "accent_cool", None)
    if warm is not None and cool is not None:
        theme.accent_warm, theme.accent_cool = cool, warm


class ThemeChoice(BaseModel):
    """The user's persisted theme selection."""

    palette: str = DEFAULT_PALETTE
    night_mode: bool = False

    @field_validator("palette")
    @classmethod
    def _check_palette(cls, v: str) -> str:
        return v if v in PALETTES else DEFAULT_PALETTE


def resolve_theme_path() -> Path:
    """Locate ``theme.json``: ``$CYBERDECK_THEME`` -> /etc/cyberdeck -> ~/.config."""
    if env := os.getenv("CYBERDECK_THEME"):
        return Path(env)
    system_dir = Path("/etc/cyberdeck")
    if system_dir.is_dir():
        return system_dir / "theme.json"
    return Path.home() / ".config" / "cyberdeck" / "theme.json"


class ThemeStore:
    """Load/save :class:`ThemeChoice` as ``theme.json`` (atomic)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or resolve_theme_path()

    def load(self) -> ThemeChoice:
        if not self.path.exists():
            return ThemeChoice()
        try:
            return ThemeChoice.model_validate(json.loads(self.path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError, ValueError) as exc:
            logger.warning("Invalid theme choice at %s (%s); using defaults", self.path, exc)
            return ThemeChoice()

    def save(self, choice: ThemeChoice) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(choice.model_dump(), indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)


def apply_choice(theme: Any, choice: ThemeChoice) -> None:
    """Apply a full :class:`ThemeChoice` (palette then night swap) onto *theme*."""
    apply_palette(theme, choice.palette)
    if choice.night_mode:
        apply_night(theme)
