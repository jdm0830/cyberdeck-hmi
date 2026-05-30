# CyberDeckOS — Backlight Service

"""Read/adjust display brightness via ``/sys/class/backlight``.

On the deck the backlight is a sysfs device (PWM/GPIO on the Waveshare HAT or a
DSI panel). Writing ``brightness`` usually needs root or group access — the
install side can grant that with a udev rule; here writes are best-effort and
surface failures rather than crashing. On a dev machine with no backlight the
service reports "unavailable" and the UI disables the control.
"""

from __future__ import annotations

from pathlib import Path

SYS_BACKLIGHT = Path("/sys/class/backlight")


class Backlight:
    """A single sysfs backlight device."""

    def __init__(self, device_dir: Path) -> None:
        self.dir = device_dir

    @property
    def name(self) -> str:
        return self.dir.name

    @property
    def max_brightness(self) -> int:
        try:
            return max(1, int((self.dir / "max_brightness").read_text().strip()))
        except (OSError, ValueError):
            return 1

    def raw(self) -> int:
        """Current raw brightness (prefers actual_brightness if present)."""
        for fname in ("actual_brightness", "brightness"):
            try:
                return int((self.dir / fname).read_text().strip())
            except (OSError, ValueError):
                continue
        return 0

    def percent(self) -> int:
        return round(100 * self.raw() / self.max_brightness)

    def set_percent(self, pct: int) -> None:
        """Set brightness to *pct* (0..100). Raises OSError if not writable."""
        pct = max(0, min(100, pct))
        # Keep a usable floor: never let the TUI black the panel out completely.
        raw = max(1, round(pct / 100 * self.max_brightness))
        (self.dir / "brightness").write_text(str(raw))

    @property
    def writable(self) -> bool:
        import os

        return os.access(self.dir / "brightness", os.W_OK)


def discover(root: Path = SYS_BACKLIGHT) -> Backlight | None:
    """Return the first backlight device, or ``None`` if none exist."""
    if not root.is_dir():
        return None
    try:
        devices = sorted(p for p in root.iterdir() if (p / "brightness").exists())
    except OSError:
        return None
    return Backlight(devices[0]) if devices else None
