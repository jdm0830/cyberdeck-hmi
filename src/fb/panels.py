# CyberDeck framebuffer HMI — data-driven service screens (Controls, Network)

"""Build the screens whose content is live device state, on demand.

Like :mod:`src.fb.catalog`, these return screen *dicts* in the loader's shape so
the runtime shows them through the normal pipeline. They read the same service
layer as the Textual UI — :mod:`src.services.quick_controls` and
:mod:`src.services.netinfo` — and snapshot it at build time; navigating back into
a screen rebuilds it, so state is always current.

``ctl:*`` toggles are live (:func:`ctl_action`). Flipping a radio from the panel
really can drop the deck's own Wi-Fi, so the runtime puts a confirm in front of
the two that reach the link the deck is administered over — Wi-Fi and airplane.
"""

from __future__ import annotations

from typing import Any


def _onoff(blocked: bool | None) -> tuple[str, bool]:
    """(label suffix, is_on) for a radio's ``blocked`` tri-state."""
    if blocked is None:
        return "—", False
    return ("OFF", False) if blocked else ("ON", True)


def controls_screen() -> dict[str, Any]:
    """Controls: Wi-Fi / Bluetooth / Airplane / Volume with live state tiles."""
    from src.services import quick_controls as qc

    states = qc.radio_states()
    wifi_txt, wifi_on = _onoff(states.get("wifi"))
    bt_txt, bt_on = _onoff(states.get("bluetooth"))
    air = qc.airplane_engaged(states)
    vol = qc.get_volume()

    def tile(
        tid: str, label: str, action: str, icon: str, hue: str, *, on: bool, warn: bool = False
    ) -> dict:
        fill = ("accent2" if warn else "accent") if on else "surface"
        return {
            "id": tid,
            "label": label,
            "action": action,
            "fill": fill,
            "color": "bg" if on else "text",
            "icon": icon,
            "icon_color": hue,
        }

    items = [
        tile("wifi", f"Wi-Fi {wifi_txt}", "ctl:wifi", "wifi", "#5cff8f", on=wifi_on),
        tile("bt", f"Bluetooth {bt_txt}", "ctl:bluetooth", "bluetooth", "#4a9eff", on=bt_on),
        tile(
            "air",
            "Airplane " + ("ON" if air else "OFF"),
            "ctl:airplane",
            "plane",
            "#ffb800",
            on=bool(air),
            warn=True,
        ),
        tile(
            "vol",
            f"Volume {vol}%" if vol is not None else "Volume —",
            "ctl:volume",
            "speaker",
            "#c792ff",
            on=False,
        ),
    ]
    return {
        "id": "controls",
        "background": "bg",
        "chrome": {"kind": "standard", "title": "CONTROLS", "accent": "accent"},
        "regions": [
            {
                "id": "grid",
                "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"],
                "grid": {"columns": 2, "rows": 2, "gap": "GAP", "text_size": 14},
            }
        ],
        "items": items,
    }


def network_screen() -> dict[str, Any]:
    """Network: one row per live interface — icon, name, and IP (the real one)."""
    from src.fb import layout
    from src.services import netinfo

    try:
        ifaces = [i for i in netinfo.list_interfaces() if i.up]
    except Exception:  # noqa: BLE001
        ifaces = []

    regions: list[dict[str, Any]] = [
        {
            "id": "content",
            "rect": [layout.BODY_X, layout.BODY_Y, layout.BODY_W, layout.BODY_H],
            "fill": "surface",
        }
    ]
    x, w = layout.BODY_X + 8, layout.BODY_W - 16
    row_h = 26
    if not ifaces:
        regions.append(
            {
                "id": "offline",
                "rect": [x, layout.BODY_Y + 10, w, 20],
                "z": 1,
                "text": {"value": "✖  offline", "color": "accent2", "size": 14, "align": "left"},
            }
        )
    # Drawn glyph per interface kind. The network *status-bar* icon collapses
    # every kind into the one orange RSS mark; here, where there's room for a
    # row each, a wired link should look different from a wireless one — so
    # these route through the ordinary drawers (which honour icon_color) rather
    # than the RSS network path that `wifi`/`eth` names trigger.
    kind_icon = {
        "wifi": ("signal-bars", "#5cff8f"),
        "ethernet": ("socket-outlet", "#3ff0c8"),
    }
    for i, iface in enumerate(ifaces[:6]):
        y = layout.BODY_Y + 8 + i * row_h
        glyph, hue = kind_icon.get(iface.kind, ("nodes-link", "#6cc0ff"))
        regions.append(
            {
                "id": f"ic-{iface.name}",
                "rect": [x, y + 1, 16, 16],
                "z": 1,
                "icon": {"name": glyph, "color": hue},
            }
        )
        regions.append(
            {
                "id": f"if-{iface.name}",
                "rect": [x + 22, y, 118, 20],
                "z": 1,
                "text": {"value": iface.label, "color": "text", "size": 13, "align": "left"},
            }
        )
        regions.append(
            {
                "id": f"ip-{iface.name}",
                "rect": [x + 140, y, w - 140, 20],
                "z": 1,
                "text": {"value": iface.ip or "—", "color": "accent", "size": 13, "align": "right"},
            }
        )
    return {
        "id": "network",
        "background": "bg",
        "chrome": {"kind": "standard", "title": "NETWORK", "accent": "accent2"},
        "regions": regions,
    }


def clipboard_screen() -> dict[str, Any]:
    """Clipboard history: the persisted copied values as a paginated grid.

    Reads the same store the Textual UI writes (``ClipboardStore``). Tapping an
    entry fires ``clip:<index>`` — the runtime opens the copy/paste modal for it.
    """
    from src.services.clipboard import ClipboardStore

    try:
        entries = ClipboardStore().load().entries
    except Exception:  # noqa: BLE001
        entries = []

    if not entries:
        from src.fb import layout

        return {
            "id": "clipboard",
            "background": "bg",
            "chrome": {"kind": "standard", "title": "CLIPBOARD", "accent": "accent"},
            "regions": [
                {
                    "id": "empty",
                    "rect": [layout.BODY_X + 8, layout.BODY_Y + 10, layout.BODY_W - 16, 20],
                    "z": 1,
                    "text": {"value": "Nothing copied yet", "color": "muted", "size": 14},
                }
            ],
        }

    def _short(value: str) -> str:
        v = value.replace("\n", " ").strip()
        return v if len(v) <= 26 else v[:25] + "…"

    items = [
        {"id": str(i), "label": _short(e.value), "action": f"clip:{i}", "icon": "clipboard"}
        for i, e in enumerate(entries)
    ]
    return {
        "id": "clipboard",
        "background": "bg",
        "chrome": {"kind": "nav", "title": "CLIPBOARD", "accent": "accent"},
        "regions": [
            {
                "id": "grid",
                "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"],
                "grid": {"columns": 1, "rows": 5, "gap": "GAP", "text_size": 12},
            }
        ],
        "items": items,
    }


VOLUME_STEP = 10


def ctl_action(op: str) -> dict[str, Any] | None:
    """Apply a CONTROLS toggle, returning the rebuilt screen — ``None`` if it
    couldn't act.

    ``None`` is the "this deck can't do that" signal the runtime turns into an
    alert, and it is not hypothetical: ``volume_backend()`` reports ``amixer``
    whenever the *binary* exists, so a deck with no soundcard claims a mixer it
    cannot attach to. Better a visible "not available" than a control that looks
    live and silently does nothing.

    Radios read as ``blocked``, so toggling one is ``set_radio(on=blocked)``.
    """
    from src.services import quick_controls as qc

    if op in ("wifi", "bluetooth"):
        blocked = qc.radio_states().get(op)
        if blocked is None or not qc.set_radio(op, on=blocked):
            return None
    elif op == "airplane":
        engaged = qc.airplane_engaged(qc.radio_states())
        if engaged is None or not qc.set_airplane(not engaged):
            return None
    elif op == "volume":
        current = qc.get_volume()
        if current is None:
            return None
        # Step up and wrap, because a tile is one button: there is nowhere to
        # put "down" until this grows into a slider.
        nxt = 0 if current >= 100 else min(100, current + VOLUME_STEP)
        if not qc.set_volume(nxt):
            return None
    else:
        return None
    return controls_screen()


def screen_source(name: str) -> dict[str, Any] | None:
    """Screen dict for a data-driven *name*, or None to fall back to YAML."""
    if name == "controls":
        return controls_screen()
    if name == "network":
        return network_screen()
    if name == "clipboard":
        return clipboard_screen()
    if name == "bluetooth":
        from src.fb.bluetooth_panel import bluetooth_screen

        return bluetooth_screen()
    from src.fb.settings_panels import settings_screen

    return settings_screen(name)
