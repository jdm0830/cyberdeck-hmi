# CyberDeckOS — Power / Battery Service

"""Read battery state from ``/sys/class/power_supply/*``.

On the deck a battery HAT (or a USB-PD gauge) exposes a power-supply class
device with ``capacity`` / ``status`` / ``voltage_now`` and either energy- or
charge-based fuel-gauge files. This module provides pure parse helpers plus
filesystem readers that degrade gracefully: on a dev box with no battery the
reader returns ``None`` and the UI shows a friendly note instead of crashing.

Two unit conventions appear in sysfs:
  * energy/power devices report µWh / µW   (``energy_now``, ``energy_full``)
  * charge/current devices report µAh / µA  (``charge_now``, ``charge_full``)
We support both and derive a percentage + a runtime estimate from whichever is
present, falling back to the kernel-provided ``capacity`` for the percentage.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

SYS_POWER_SUPPLY = Path("/sys/class/power_supply")

# status strings the kernel emits in `status`
_CHARGING = {"Charging", "Full"}


@dataclass(frozen=True)
class Battery:
    """A parsed snapshot of a single battery's state.

    All optional fields are ``None`` when the underlying sysfs file is absent.
    """

    name: str
    percent: int | None  # 0..100
    status: str  # e.g. "Charging", "Discharging", "Full", "Unknown"
    voltage_v: float | None  # volts
    current_a: float | None  # amps (magnitude)
    runtime_min: int | None  # estimated minutes to empty/full

    @property
    def charging(self) -> bool:
        return self.status in _CHARGING


def _read(d: Path, name: str) -> str | None:
    try:
        return (d / name).read_text().strip()
    except OSError:
        return None


def _read_int(d: Path, name: str) -> int | None:
    raw = _read(d, name)
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def percent_from(capacity: int | None, now: int | None, full: int | None) -> int | None:
    """Best-effort battery percentage.

    Prefers the kernel's ``capacity`` (already 0..100); otherwise derives it
    from ``*_now`` / ``*_full``. Returns ``None`` when nothing usable exists.
    """
    if capacity is not None:
        return max(0, min(100, capacity))
    if now is not None and full is not None and full > 0:
        return max(0, min(100, round(100 * now / full)))
    return None


def runtime_minutes(
    now: int | None, rate: int | None, *, charging: bool, full: int | None
) -> int | None:
    """Estimate minutes remaining from charge/energy ``now`` and a ``rate``.

    ``now`` and ``full`` are µAh/µWh; ``rate`` is the matching µA/µW draw. When
    discharging we estimate time-to-empty from ``now``; when charging we
    estimate time-to-full from ``full - now``. Returns ``None`` if the rate is
    missing or zero (e.g. idle / full).
    """
    if rate is None or rate <= 0:
        return None
    if charging:
        if full is None or now is None or full <= now:
            return None
        remaining = full - now
    else:
        if now is None:
            return None
        remaining = now
    return max(0, round(60 * remaining / rate))


def read_battery(d: Path) -> Battery:
    """Parse a single ``/sys/class/power_supply/<name>`` directory."""
    status = _read(d, "status") or "Unknown"
    charging = status in _CHARGING

    capacity = _read_int(d, "capacity")
    voltage_uv = _read_int(d, "voltage_now")
    current_ua = _read_int(d, "current_now")

    # Energy (µWh/µW) takes priority, then charge (µAh/µA).
    energy_now = _read_int(d, "energy_now")
    energy_full = _read_int(d, "energy_full")
    charge_now = _read_int(d, "charge_now")
    charge_full = _read_int(d, "charge_full")
    power_uw = _read_int(d, "power_now")

    if energy_now is not None or energy_full is not None:
        now, full, rate = energy_now, energy_full, power_uw
    else:
        now, full, rate = charge_now, charge_full, (abs(current_ua) if current_ua else None)

    percent = percent_from(capacity, now, full)
    runtime = runtime_minutes(now, rate, charging=charging, full=full)

    return Battery(
        name=d.name,
        percent=percent,
        status=status,
        voltage_v=(voltage_uv / 1_000_000) if voltage_uv is not None else None,
        current_a=(abs(current_ua) / 1_000_000) if current_ua is not None else None,
        runtime_min=runtime,
    )


def _is_battery(d: Path) -> bool:
    return (_read(d, "type") or "").strip() == "Battery"


def discover(root: Path = SYS_POWER_SUPPLY) -> Battery | None:
    """Return the first battery under *root*, or ``None`` if none exist.

    Mains/USB ``type == "Mains"`` devices are skipped. Returns ``None`` on a
    dev box with no ``/sys/class/power_supply`` (or no Battery-type device).
    """
    if not root.is_dir():
        return None
    try:
        candidates = sorted(p for p in root.iterdir() if p.is_dir())
    except OSError:
        return None
    for d in candidates:
        if _is_battery(d):
            return read_battery(d)
    return None


def format_runtime(minutes: int | None) -> str:
    """Human-friendly ``Xh Ym`` (or ``Ym``) from a minute count."""
    if minutes is None:
        return "—"
    h, m = divmod(max(0, minutes), 60)
    return f"{h}h {m:02d}m" if h else f"{m}m"
