# CyberDeckOS — User Preferences

"""Deck UI preferences (currently the clock) + atomic persistence.

Separate from ``input-map.json`` (controller remap) — this is display/UX state
the user sets from Settings. Loaded once into ``app.prefs`` at boot; the status
bar and Clock settings screen both format time through :func:`format_clock`.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

logger = logging.getLogger(__name__)

CLOCK_FORMATS = ["24h", "12h"]

# Curated, manually-selectable timezones (cycler-friendly). "system" = local.
TIMEZONES = [
    "system",
    "UTC",
    "Pacific/Honolulu",
    "America/Anchorage",
    "America/Los_Angeles",
    "America/Denver",
    "America/Chicago",
    "America/New_York",
    "America/Sao_Paulo",
    "Europe/London",
    "Europe/Paris",
    "Europe/Berlin",
    "Europe/Moscow",
    "Africa/Cairo",
    "Africa/Johannesburg",
    "Asia/Dubai",
    "Asia/Kolkata",
    "Asia/Bangkok",
    "Asia/Shanghai",
    "Asia/Tokyo",
    "Asia/Seoul",
    "Australia/Sydney",
    "Pacific/Auckland",
]


class ClockConfig(BaseModel):
    format: str = "24h"  # 24h | 12h
    timezone: str = "system"  # "system" or an IANA name
    show_seconds: bool = False
    show_date: bool = False

    @field_validator("format")
    @classmethod
    def _check_format(cls, v: str) -> str:
        return v if v in CLOCK_FORMATS else "24h"

    @field_validator("timezone")
    @classmethod
    def _check_tz(cls, v: str) -> str:
        if v == "system":
            return v
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError, OSError):
            return "system"
        return v


class Preferences(BaseModel):
    clock: ClockConfig = Field(default_factory=ClockConfig)


def _zone(timezone: str) -> ZoneInfo | None:
    if timezone == "system":
        return None
    try:
        return ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return None


def format_clock(cfg: ClockConfig, now: datetime | None = None) -> str:
    """Format the time per *cfg*. Pass *now* (already in the desired zone) in
    tests; otherwise the current time in the configured timezone is used."""
    if now is None:
        now = datetime.now(_zone(cfg.timezone))
    parts: list[str] = []
    if cfg.show_date:
        parts.append(now.strftime("%a %d %b"))
    if cfg.format == "12h":
        fmt = "%I:%M:%S %p" if cfg.show_seconds else "%I:%M %p"
        parts.append(now.strftime(fmt).lstrip("0"))
    else:
        parts.append(now.strftime("%H:%M:%S" if cfg.show_seconds else "%H:%M"))
    return "  ".join(parts)


def resolve_prefs_path() -> Path:
    if env := os.getenv("CYBERDECK_PREFS"):
        return Path(env)
    system_dir = Path("/etc/cyberdeck")
    if system_dir.is_dir():
        return system_dir / "prefs.json"
    return Path.home() / ".config" / "cyberdeck" / "prefs.json"


class PrefsStore:
    """Load/save :class:`Preferences` as ``prefs.json`` (atomic)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or resolve_prefs_path()

    def load(self) -> Preferences:
        if not self.path.exists():
            return Preferences()
        try:
            return Preferences.model_validate(json.loads(self.path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError, ValueError) as exc:
            logger.warning("Invalid prefs at %s (%s); using defaults", self.path, exc)
            return Preferences()

    def save(self, prefs: Preferences) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(prefs.model_dump(), indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)
