# CyberDeckOS — User Preferences

"""Deck UI preferences (clock, screensaver, boot splash) + atomic persistence.

Separate from ``input-map.json`` (controller remap) — this is display/UX state
the user sets from Settings. Loaded once into ``app.prefs`` at boot; the status
bar and Clock settings screen both format time through :func:`format_clock`.

Both UIs read this file: the Textual app wires :class:`ScreensaverConfig` into
its :class:`~src.services.idle_watcher.IdleWatcher`, and the fb HMI's Settings
pages (:mod:`src.fb.settings_panels`) edit it.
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


# Screensaver modes match the Textual ``ScreenSaverScreen`` names so one pref
# drives both UIs; "off" disables the idle trip entirely.
SCREENSAVER_MODES = ["matrix", "skull", "off"]
IDLE_CHOICES = [30, 60, 120, 300, 600, 900]
DIM_CHOICES = [0, 5, 10, 20, 40]


class ScreensaverConfig(BaseModel):
    """When to blank/dim the panel and what to show while idle."""

    mode: str = "matrix"  # matrix | skull | off
    idle_seconds: int = 120
    dim_percent: int = 10

    @property
    def enabled(self) -> bool:
        return self.mode != "off"

    @field_validator("mode")
    @classmethod
    def _check_mode(cls, v: str) -> str:
        return v if v in SCREENSAVER_MODES else "matrix"

    @field_validator("idle_seconds")
    @classmethod
    def _clamp_idle(cls, v: int) -> int:
        return max(5, min(3600, v))

    @field_validator("dim_percent")
    @classmethod
    def _clamp_dim(cls, v: int) -> int:
        return max(0, min(100, v))


SPLASH_SECONDS = [1.0, 1.5, 2.0, 3.0, 5.0]


class BootSplashConfig(BaseModel):
    """The animation played over the panel once, while the fb HMI comes up.

    Three different things are called a splash in this repo; this is the fb one:

    - **this** — the rain the fb HMI paints itself, straight to ``/dev/fb0``,
      before its first screen (:func:`src.fb.screensaver.play_boot_splash`).
    - :class:`src.services.prefs.ScreensaverConfig` — the *same* renderer, but
      tripped by idleness rather than by startup.
    - ``src.models.BootConfig`` / ``SplashConfig`` — the Textual app's boot
      sequence. Unrelated, and not read here.

    ``mode`` shares :data:`SCREENSAVER_MODES` because it drives the same
    :class:`~src.fb.screensaver.RainField`: ``skull`` sees the rain through the
    Jack silhouette, ``matrix`` is the bare field, ``off`` skips it.
    """

    mode: str = "skull"  # skull | matrix | off
    seconds: float = 2.0

    @property
    def enabled(self) -> bool:
        return self.mode != "off" and self.seconds > 0

    @field_validator("mode")
    @classmethod
    def _check_mode(cls, v: str) -> str:
        return v if v in SCREENSAVER_MODES else "skull"

    @field_validator("seconds")
    @classmethod
    def _clamp_seconds(cls, v: float) -> float:
        # Capped low on purpose: this animation sits between power-on and a
        # usable deck, so it can annoy in a way the idle screensaver never does.
        return max(0.0, min(10.0, float(v)))


class Preferences(BaseModel):
    clock: ClockConfig = Field(default_factory=ClockConfig)
    screensaver: ScreensaverConfig = Field(default_factory=ScreensaverConfig)
    boot_splash: BootSplashConfig = Field(default_factory=BootSplashConfig)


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
