# CyberDeck framebuffer HMI — default live-binding providers

"""Wire the existing service layer to binding keys, unchanged.

Each provider is a zero-arg ``() -> str`` used by :mod:`src.fb.bindings` to fill
a ``{key}`` placeholder. The services (netinfo, system_stats, power) are reused
as-is — this module is only the thin adapter that formats their output for a
14px status band and swallows failures into a short fallback so a missing sensor
never blanks the bar.

Keys: ``clock`` ``net`` ``batt``. The status bar is **icon-based** (like the
Textual bar): ``net`` is connection glyphs, not an SSID + IP dump; ``batt`` is a
charge glyph + percent, blank when unsensed; ``clock`` carries a small clock
glyph. :func:`default_providers` returns the dict the runtime installs on the
deck; tests pass their own.
"""

from __future__ import annotations

import time
from collections.abc import Callable

Provider = Callable[[], str]


def _clock() -> str:
    return time.strftime("%H:%M")  # the drawn clock icon sits beside this


def _net() -> str:
    from src.services import netinfo

    try:
        return netinfo.status_icons()  # e.g. "⊕ ≋" — online + link glyphs, no IP
    except Exception:  # noqa: BLE001
        return "✖"


def _netstate() -> str:
    """Network state for the drawn status icon: on / off / eth / none.

    ``eth`` = a wired link is up; ``on`` = Wi-Fi associated with an IP;
    ``off`` = the Wi-Fi radio is blocked; ``none`` = nothing up.
    """
    from src.services import netinfo, quick_controls

    try:
        up = [i for i in netinfo.list_interfaces() if i.up]
        if any(i.kind == "ethernet" for i in up):
            return "eth"
        if any(i.kind == "wifi" and i.ip for i in up):
            return "on"
        if quick_controls.radio_states().get("wifi") is True:  # blocked
            return "off"
        return "none"
    except Exception:  # noqa: BLE001
        return "none"


def _batt() -> str:
    from src.services import power

    try:
        bat = power.discover()
        if bat is None or bat.percent is None:
            return ""  # no battery sensed on this deck -> nothing beside the icon
        return f"{bat.percent}%"  # charge state shows via the drawn icon
    except Exception:  # noqa: BLE001
        return ""


def _clipcount() -> str:
    """Number of clipboard entries (persisted store); blank when empty."""
    from src.services.clipboard import ClipboardStore

    try:
        n = len(ClipboardStore().load().entries)
        return str(n) if n else ""
    except Exception:  # noqa: BLE001
        return ""


def _jobs() -> str:
    """Count of detached background jobs; blank when none.

    Reads the same process-wide registry the Jobs settings page lists, so the
    status-bar segment appears exactly when that page has something in it.
    """
    try:
        from src.services.jobs import registry

        n = len(registry.list())
        return str(n) if n else ""
    except Exception:  # noqa: BLE001
        return ""


def _bt() -> str:
    """'on' when a Bluetooth device is connected (drives the status-bar icon)."""
    try:
        from src.services import bluetooth as bt

        return "on" if bt.connected_macs() else ""
    except Exception:  # noqa: BLE001 — no adapter / bluetoothctl absent → no icon
        return ""


def default_providers() -> dict[str, Provider]:
    """Status-bar providers: netstate drives the icon; the rest fill text slots."""
    return {
        "clock": _clock,
        "net": _net,  # kept for any text consumer; the bar now uses the icon
        "netstate": _netstate,
        "batt": _batt,
        "clipcount": _clipcount,
        "jobs": _jobs,
        "bt": _bt,
    }
