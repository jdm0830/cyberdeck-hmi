# CyberDeckOS — Quick Controls Service

"""Best-effort radio (Wi-Fi / Bluetooth / airplane) and volume controls.

Everything here shells out to optional system tools (``rfkill``, ``amixer``,
``wpctl``). On a dev box where none of those exist, every function degrades
gracefully: state reads return ``None`` ("unknown") and actions report failure
instead of raising. The screen layer turns those signals into UI notes/notify.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess

logger = logging.getLogger(__name__)

# rfkill "type" strings we care about, mapped to a friendly key.
_RFKILL_TYPES = {"wlan": "wifi", "bluetooth": "bluetooth"}

_TIMEOUT = 4.0


def _have(tool: str) -> bool:
    return shutil.which(tool) is not None


def _run(args: list[str]) -> subprocess.CompletedProcess[str] | None:
    """Run *args*, returning the completed process or ``None`` on any failure."""
    if not args or not _have(args[0]):
        return None
    try:
        return subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:  # pragma: no cover - env dependent
        logger.warning("command %s failed: %s", args, exc)
        return None


# --------------------------------------------------------------------------- #
# rfkill (Wi-Fi / Bluetooth / airplane)
# --------------------------------------------------------------------------- #


def parse_rfkill_json(text: str) -> dict[str, bool]:
    """Parse ``rfkill --output-json`` output into ``{key: blocked}``.

    Keys are our friendly names ("wifi", "bluetooth"). ``blocked`` is ``True``
    when the radio is soft- or hard-blocked (i.e. OFF). Unknown/extra device
    types are ignored. Robust to either soft/hard being "blocked"/"unblocked"
    strings or booleans.
    """
    out: dict[str, bool] = {}
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return out
    # rfkill wraps the list under a single top-level key (often "rfkilldevices").
    rows: list = []
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list):
                rows = value
                break
    elif isinstance(data, list):
        rows = data
    for row in rows:
        if not isinstance(row, dict):
            continue
        rtype = str(row.get("type", "")).lower()
        key = _RFKILL_TYPES.get(rtype)
        if key is None:
            continue
        blocked = _blocked(row.get("soft")) or _blocked(row.get("hard"))
        # If any device of a type is unblocked, treat the type as ON.
        out[key] = out.get(key, True) and blocked
    return out


def _blocked(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"blocked", "1", "true", "yes"}


def _rfkill_sysfs() -> dict[str, bool]:
    """Radio block state from /sys/class/rfkill — the kernel interface, present on
    every version (no ``rfkill`` binary needed). ``{key: blocked}``."""
    from pathlib import Path

    base = Path("/sys/class/rfkill")
    if not base.is_dir():
        return {}
    agg: dict[str, bool] = {}
    for d in sorted(base.glob("rfkill*")):
        try:
            typ = (d / "type").read_text().strip()
            soft = (d / "soft").read_text().strip()
            hard = (d / "hard").read_text().strip()
        except OSError:
            continue
        key = _RFKILL_TYPES.get(typ)
        if key is None:
            continue
        blocked = soft == "1" or hard == "1"
        # Any UNblocked device of a type => that type is ON (not blocked).
        agg[key] = agg.get(key, True) and blocked
    return agg


def radio_states() -> dict[str, bool | None]:
    """Return ``{"wifi": blocked?, "bluetooth": blocked?}``.

    ``True`` = blocked/off, ``False`` = unblocked/on, ``None`` = unknown.
    Reads sysfs first (version-independent); falls back to the ``rfkill`` binary,
    whose JSON flag spelling has been both ``--json`` and ``--output-json`` across
    util-linux versions.
    """
    result: dict[str, bool | None] = {"wifi": None, "bluetooth": None}
    sysfs = _rfkill_sysfs()
    for key in result:
        if key in sysfs:
            result[key] = sysfs[key]
    if any(v is not None for v in result.values()):
        return result
    for flag in ("--json", "--output-json"):
        proc = _run(["rfkill", flag])
        if proc is not None and proc.returncode == 0 and proc.stdout.strip():
            parsed = parse_rfkill_json(proc.stdout)
            for key in result:
                if key in parsed:
                    result[key] = parsed[key]
            return result
    return result


def set_radio(key: str, *, on: bool) -> bool:
    """Block/unblock a radio ("wifi" | "bluetooth" | "all"). Returns success."""
    action = "unblock" if on else "block"
    proc = _run(["rfkill", action, key])
    return proc is not None and proc.returncode == 0


def set_airplane(on: bool) -> bool:
    """Airplane mode ON = block all radios; OFF = unblock all."""
    # on=True means airplane engaged -> block everything.
    return set_radio("all", on=not on)


def airplane_engaged(states: dict[str, bool | None]) -> bool | None:
    """Airplane is "on" only when every known radio is blocked."""
    known = [v for v in states.values() if v is not None]
    if not known:
        return None
    return all(known)


# --------------------------------------------------------------------------- #
# Volume (amixer or wpctl)
# --------------------------------------------------------------------------- #

_WP_DEFAULT_SINK = "@DEFAULT_AUDIO_SINK@"


def parse_amixer(text: str) -> int | None:
    """Pull the first ``[NN%]`` percentage out of ``amixer get`` output."""
    import re

    m = re.search(r"\[(\d{1,3})%\]", text)
    if not m:
        return None
    return max(0, min(100, int(m.group(1))))


def parse_wpctl(text: str) -> int | None:
    """Parse ``wpctl get-volume`` output ("Volume: 0.55" -> 55)."""
    import re

    m = re.search(r"Volume:\s*([0-9]*\.?[0-9]+)", text)
    if not m:
        return None
    try:
        return max(0, min(100, round(float(m.group(1)) * 100)))
    except ValueError:
        return None


def volume_backend() -> str | None:
    """Return the available volume backend name, or ``None``."""
    if _have("amixer"):
        return "amixer"
    if _have("wpctl"):
        return "wpctl"
    return None


def get_volume() -> int | None:
    """Current master volume percent, or ``None`` if no backend."""
    backend = volume_backend()
    if backend == "amixer":
        proc = _run(["amixer", "get", "Master"])
        if proc and proc.returncode == 0:
            return parse_amixer(proc.stdout)
    elif backend == "wpctl":
        proc = _run(["wpctl", "get-volume", _WP_DEFAULT_SINK])
        if proc and proc.returncode == 0:
            return parse_wpctl(proc.stdout)
    return None


def set_volume(pct: int) -> bool:
    """Set master volume to *pct* (0..100). Returns success."""
    pct = max(0, min(100, pct))
    backend = volume_backend()
    if backend == "amixer":
        proc = _run(["amixer", "set", "Master", f"{pct}%"])
        return proc is not None and proc.returncode == 0
    if backend == "wpctl":
        proc = _run(["wpctl", "set-volume", _WP_DEFAULT_SINK, f"{pct / 100:.2f}"])
        return proc is not None and proc.returncode == 0
    return False
