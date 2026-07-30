# CyberDeck framebuffer HMI — Bluetooth setup screen + actions

"""The Bluetooth page: scan, pair, connect — built from live ``bluetoothctl`` state.

Like :mod:`src.fb.catalog`/:mod:`src.fb.panels`, :func:`bluetooth_screen` returns
a screen *dict* the runtime shows through the normal pipeline; rebuilding it
re-reads the adapter so state is current. :func:`bt_action` performs the
non-interactive ops (scan/refresh/connect/disconnect) and returns the rebuilt
screen; pairing is interactive (a keyboard shows a passkey) so it runs in the
HMI terminal via :func:`bt_pair_command`.

Tile actions:
- new device  → ``bt:pair:<mac>``       (terminal pairing)
- paired      → ``bt:connect:<mac>``
- connected   → ``bt:disconnect:<mac>``
plus ``bt:scan`` (timed discovery) and ``bt:refresh`` (re-list).
"""

from __future__ import annotations

from typing import Any

_STATUS_ORDER = {"connected": 0, "paired": 1, "new": 2}


def _notice(title: str, message: str) -> dict[str, Any]:
    return {
        "id": "bluetooth",
        "background": "bg",
        "chrome": {"kind": "standard", "title": title, "accent": "accent"},
        "regions": [
            {"id": "content", "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"], "fill": "surface"},
            {
                "id": "msg",
                "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"],
                "z": 1,
                "text": {"value": message, "color": "text", "size": 13, "align": "center"},
            },
        ],
    }


def bluetooth_screen() -> dict[str, Any]:
    """A nav grid: Scan + Refresh, then devices (connected/paired first)."""
    from src.services import bluetooth as bt

    if not bt.adapter_present():
        return _notice("BLUETOOTH", "No Bluetooth adapter found")
    bt.power_on()

    paired = bt.paired_macs()
    connected = bt.connected_macs()
    devices = bt.list_devices()

    def status(mac: str) -> str:
        if mac in connected:
            return "connected"
        return "paired" if mac in paired else "new"

    devices.sort(key=lambda d: (_STATUS_ORDER[status(d[0])], d[1].lower()))

    items: list[dict[str, Any]] = [
        {
            "id": "scan",
            "label": "Scan",
            "action": "bt:scan",
            "fill": "accent",
            "color": "bg",
            "icon": "scan-ring",
            "icon_color": "#4a9eff",
        },
        {
            "id": "refresh",
            "label": "Refresh",
            "action": "bt:refresh",
            "icon": "reboot",
            "icon_color": "#4a9eff",
        },
    ]
    _ACTION = {"connected": "bt:disconnect:", "paired": "bt:connect:", "new": "bt:pair:"}
    _BADGE = {"connected": "conn", "paired": "pair", "new": "new"}
    # A connected device reads green; paired/new stay the adapter blue.
    _HUE = {"connected": "#5cff8f", "paired": "#4a9eff", "new": "#4a9eff"}
    for mac, name in devices:
        st = status(mac)
        items.append(
            {
                "id": f"dev-{mac.replace(':', '')}",
                "label": name[:16],
                "action": _ACTION[st] + mac,
                "badge": _BADGE[st],
                "fill": "accent" if st == "connected" else "surface",
                "color": "bg" if st == "connected" else "text",
                "icon": "bluetooth",
                "icon_color": _HUE[st],
            }
        )
    return {
        "id": "bluetooth",
        "background": "bg",
        "chrome": {"kind": "nav", "title": "BLUETOOTH", "accent": "accent"},
        "regions": [
            {
                "id": "grid",
                "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"],
                "grid": {
                    "columns": 2,
                    "rows": 3,
                    "gap": "GAP",
                    "tile_fill": "surface",
                    "tile_color": "text",
                    "text_size": 12,
                },
            }
        ],
        "items": items,
    }


def bt_pair_command(mac: str) -> str:
    """Shell for interactive pairing of *mac*, to run in the HMI terminal."""
    from src.services import bluetooth as bt

    return bt.pair_command(mac)


def bt_action(rest: str) -> dict[str, Any] | None:
    """Perform a non-interactive bt op (``rest`` = the part after ``bt:``).

    Returns the rebuilt Bluetooth screen for scan/refresh/connect/disconnect so
    the runtime can repaint it; returns ``None`` for ``pair:`` (handled by the
    terminal) and unknown ops.
    """
    from src.services import bluetooth as bt

    if rest == "scan":
        bt.scan(8)
    elif rest == "refresh":
        pass
    elif rest.startswith("connect:"):
        bt.connect(rest.split(":", 1)[1])
    elif rest.startswith("disconnect:"):
        bt.disconnect(rest.split(":", 1)[1])
    else:
        return None  # pair: (terminal) or unknown
    return bluetooth_screen()
