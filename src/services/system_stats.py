# CyberDeckOS — System Stats Service

"""Read live system telemetry (CPU, RAM, temperature, load, uptime) from
``/proc`` and ``/sys`` — pure stdlib, no psutil so the deck stays lean.

Parsing is split into pure ``parse_*`` helpers (unit-testable with sample text)
and thin readers that pull the real files and tolerate missing ones.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PROC = Path("/proc")
THERMAL = Path("/sys/class/thermal")
CPUFREQ = Path("/sys/devices/system/cpu")


# --------------------------------------------------------------------------- #
# Pure parsers
# --------------------------------------------------------------------------- #


@dataclass
class MemInfo:
    total_kb: int
    available_kb: int

    @property
    def used_kb(self) -> int:
        return max(0, self.total_kb - self.available_kb)

    @property
    def percent(self) -> float:
        return 100.0 * self.used_kb / self.total_kb if self.total_kb else 0.0


def parse_meminfo(text: str) -> MemInfo:
    """Parse ``/proc/meminfo`` text into total/available KiB."""
    vals: dict[str, int] = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        rest = rest.strip()
        if rest:
            vals[key.strip()] = int(rest.split()[0])
    total = vals.get("MemTotal", 0)
    # MemAvailable is the right figure; fall back to free+buffers+cached.
    avail = vals.get(
        "MemAvailable",
        vals.get("MemFree", 0) + vals.get("Buffers", 0) + vals.get("Cached", 0),
    )
    return MemInfo(total_kb=total, available_kb=min(avail, total) if total else avail)


def parse_stat_cpus(text: str) -> dict[str, tuple[int, int]]:
    """Parse ``/proc/stat`` into ``{cpu_name: (idle_jiffies, total_jiffies)}``.

    Includes the aggregate ``cpu`` line plus each ``cpuN``. CPU% is derived by
    diffing two snapshots (see :func:`cpu_percent_from`).
    """
    out: dict[str, tuple[int, int]] = {}
    for line in text.splitlines():
        if not line.startswith("cpu"):
            continue
        parts = line.split()
        name = parts[0]
        nums = [int(x) for x in parts[1:]]
        if len(nums) < 5:
            continue
        idle = nums[3] + (nums[4] if len(nums) > 4 else 0)  # idle + iowait
        total = sum(nums)
        out[name] = (idle, total)
    return out


def cpu_percent_from(
    prev: dict[str, tuple[int, int]], cur: dict[str, tuple[int, int]]
) -> dict[str, float]:
    """Busy percentage per cpu given two ``parse_stat_cpus`` snapshots."""
    out: dict[str, float] = {}
    for name, (idle1, total1) in prev.items():
        if name not in cur:
            continue
        idle2, total2 = cur[name]
        dt = total2 - total1
        di = idle2 - idle1
        out[name] = max(0.0, min(100.0, 100.0 * (dt - di) / dt)) if dt > 0 else 0.0
    return out


def parse_thermal(zone_type: str, temp_milli: str) -> tuple[str, float]:
    """Turn a thermal zone's ``type`` + ``temp`` (millidegree) into (label, °C)."""
    return zone_type.strip(), int(temp_milli.strip()) / 1000.0


def parse_uptime(text: str) -> float:
    """Parse ``/proc/uptime`` → seconds."""
    return float(text.split()[0])


def format_uptime(seconds: float) -> str:
    s = int(seconds)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    if d:
        return f"{d}d {h}h {m}m"
    if h:
        return f"{h}h {m}m"
    return f"{m}m {s}s"


def cpu_model_from(cpuinfo: str, dt_model: str | None) -> str:
    """Best-effort CPU/board name from /proc/cpuinfo + device-tree model."""
    if dt_model:
        return dt_model.strip().strip("\x00")
    for key in ("model name", "Hardware", "Processor", "cpu model"):
        for line in cpuinfo.splitlines():
            k, _, v = line.partition(":")
            if k.strip() == key and v.strip():
                return v.strip()
    return "Unknown CPU"


# --------------------------------------------------------------------------- #
# Readers
# --------------------------------------------------------------------------- #


def _read(path: Path, default: str = "") -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return default


def read_cpu_times() -> dict[str, tuple[int, int]]:
    return parse_stat_cpus(_read(PROC / "stat"))


def read_meminfo() -> MemInfo:
    return parse_meminfo(_read(PROC / "meminfo"))


def read_temperatures() -> list[tuple[str, float]]:
    temps: list[tuple[str, float]] = []
    if not THERMAL.is_dir():
        return temps
    try:
        zones = sorted(THERMAL.glob("thermal_zone*"))
    except OSError:
        return temps
    for z in zones:
        ttype = _read(z / "type") or z.name
        traw = _read(z / "temp")
        if traw.strip():
            try:
                temps.append(parse_thermal(ttype, traw))
            except (ValueError, IndexError):
                continue
    return temps


def read_load_avg() -> tuple[float, float, float]:
    try:
        return os.getloadavg()
    except OSError:
        return (0.0, 0.0, 0.0)


def read_uptime() -> float:
    raw = _read(PROC / "uptime")
    try:
        return parse_uptime(raw)
    except (ValueError, IndexError):
        return 0.0


def read_cpu_freqs_mhz() -> list[float]:
    freqs: list[float] = []
    try:
        cpus = sorted(CPUFREQ.glob("cpu[0-9]*"))
    except OSError:
        return freqs
    for c in cpus:
        raw = _read(c / "cpufreq" / "scaling_cur_freq")
        if raw.strip():
            try:
                freqs.append(int(raw.strip()) / 1000.0)
            except ValueError:
                continue
    return freqs


def read_cpu_model() -> str:
    dt = _read(Path("/proc/device-tree/model")) or None
    return cpu_model_from(_read(PROC / "cpuinfo"), dt)


def cpu_count() -> int:
    return os.cpu_count() or 1


@dataclass
class Snapshot:
    """A point-in-time view used by the System Info screen."""

    model: str
    cores: int
    cpu_times: dict[str, tuple[int, int]]
    mem: MemInfo
    temps: list[tuple[str, float]]
    load: tuple[float, float, float]
    uptime_s: float
    freqs_mhz: list[float] = field(default_factory=list)


def snapshot() -> Snapshot:
    """Collect a full telemetry snapshot."""
    return Snapshot(
        model=read_cpu_model(),
        cores=cpu_count(),
        cpu_times=read_cpu_times(),
        mem=read_meminfo(),
        temps=read_temperatures(),
        load=read_load_avg(),
        uptime_s=read_uptime(),
        freqs_mhz=read_cpu_freqs_mhz(),
    )
