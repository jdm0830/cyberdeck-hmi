# CyberDeck framebuffer HMI — colour names + prefs store

"""Resolve region/background colours to RGB tuples.

Screens name colours (``accent``, ``bg``, …) or inline hex (``#rrggbb``).
Named colours come from a small persisted prefs store (same atomic-JSON
pattern as :mod:`src.services.theme_prefs`) merged over :data:`DEFAULT_COLORS`,
so a future in-UI picker can retune the look without touching screen YAML.
Unknown names and malformed hex resolve to black — a bad config shows up as a
black box, never a crash.
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path

logger = logging.getLogger(__name__)

RGB = tuple[int, int, int]

_HEX = re.compile(r"#[0-9a-fA-F]{6}$")
_BLACK: RGB = (0, 0, 0)

# The Duotone Dark palette (theme_prefs) — the panel does full RGB565, so the
# fb HMI defaults to the real colours, not the fbterm ANSI-green workaround.
DEFAULT_COLORS: dict[str, str] = {
    "black": "#000000",
    "white": "#ffffff",
    "bg": "#1a1924",
    "surface": "#232130",
    "text": "#cfc9e8",
    "muted": "#6c6782",
    "border": "#2e2c3d",
    "accent": "#2ee66e",  # deck green (the panel identity) — not teal
    "accent2": "#ffb800",
}


def resolve_color(name_or_hex: str, prefs: dict[str, str] | None = None) -> RGB:
    """``#rrggbb`` or a named colour from *prefs* (default palette if None)."""
    value = name_or_hex.strip()
    if not value.startswith("#"):
        value = (prefs or DEFAULT_COLORS).get(value, "")
    if not _HEX.match(value):
        return _BLACK
    return (int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16))


def resolve_colors_path() -> Path:
    """Locate ``fb-colors.json``: ``$CYBERDECK_FB_COLORS`` -> /etc/cyberdeck -> ~/.config."""
    if env := os.getenv("CYBERDECK_FB_COLORS"):
        return Path(env)
    system_dir = Path("/etc/cyberdeck")
    if system_dir.is_dir():
        return system_dir / "fb-colors.json"
    return Path.home() / ".config" / "cyberdeck" / "fb-colors.json"


class ColorStore:
    """Load/save the named-colour overrides as ``fb-colors.json`` (atomic)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or resolve_colors_path()

    def load(self) -> dict[str, str]:
        """Defaults merged with any persisted overrides (bad file -> defaults)."""
        colors = dict(DEFAULT_COLORS)
        if not self.path.exists():
            return colors
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("Invalid fb colours at %s (%s); using defaults", self.path, exc)
            return colors
        if isinstance(data, dict):
            colors.update({k: v for k, v in data.items() if isinstance(v, str)})
        return colors

    def save(self, overrides: dict[str, str]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(overrides, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)
