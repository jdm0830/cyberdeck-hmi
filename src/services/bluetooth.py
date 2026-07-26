# CyberDeckOS — Bluetooth control (bluetoothctl wrapper)

"""Scan, pair, and connect Bluetooth devices via ``bluetoothctl`` (BlueZ ≥ 5.65).

The parsing helpers (:func:`parse_devices`, :func:`parse_info`) are pure and
unit-tested; the operations wrap ``bluetoothctl`` through an injectable
``run``/``spawn`` so they test without a radio. Non-interactive ops (list,
connect, disconnect, remove) run to completion; **pairing** a device (esp. a
keyboard, which shows a passkey) is interactive and is driven in the HMI
terminal instead — see :func:`pair_command`.

Output shapes (BlueZ 5.82, verified on the deck):
- ``bluetoothctl devices [Paired|Connected]`` → ``Device AA:BB:.. Name`` lines
  (``paired-devices`` was removed — use the ``devices Paired`` filter).
- ``bluetoothctl show`` / ``info <mac>`` → tab-indented ``Key: value`` lines.
"""

from __future__ import annotations

import contextlib
import re
import subprocess
from collections.abc import Callable

Runner = Callable[[list[str]], str]
Spawner = Callable[[list[str]], None]

_DEVICE_RE = re.compile(r"Device\s+([0-9A-Fa-f:]{17})\s*(.*)")


def _run(args: list[str], timeout: float = 12.0) -> str:
    """Run ``bluetoothctl <args>`` and return stdout (empty on failure)."""
    try:
        out = subprocess.run(
            ["bluetoothctl", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return out.stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _spawn(args: list[str]) -> None:
    """Fire-and-forget ``bluetoothctl <args>`` (used for the timed scan)."""
    with contextlib.suppress(OSError):
        subprocess.Popen(["bluetoothctl", *args], start_new_session=True)  # noqa: S603,S607


# ── pure parsers ─────────────────────────────────────────────────────────────


def parse_devices(text: str) -> list[tuple[str, str]]:
    """``Device MAC Name`` lines → ``[(mac, name)]`` (name falls back to the mac)."""
    out: list[tuple[str, str]] = []
    for line in text.splitlines():
        m = _DEVICE_RE.search(line)
        if m:
            mac = m.group(1).upper()
            out.append((mac, m.group(2).strip() or mac))
    return out


def parse_info(text: str) -> dict[str, str]:
    """Tab-indented ``Key: value`` lines (``show``/``info``) → lowercased dict."""
    info: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if ": " in stripped:
            key, value = stripped.split(": ", 1)
            info[key.strip().lower()] = value.strip()
    return info


def _yes(info: dict[str, str], key: str) -> bool:
    return info.get(key, "").lower() == "yes"


# ── operations ───────────────────────────────────────────────────────────────


def adapter_present(run: Runner = _run) -> bool:
    """Is there a Bluetooth controller at all?"""
    return "Controller" in run(["show"])


def adapter_powered(run: Runner = _run) -> bool:
    return _yes(parse_info(run(["show"])), "powered")


def power_on(run: Runner = _run) -> None:
    run(["power", "on"])


def list_devices(run: Runner = _run) -> list[tuple[str, str]]:
    return parse_devices(run(["devices"]))


def paired_macs(run: Runner = _run) -> set[str]:
    return {mac for mac, _ in parse_devices(run(["devices", "Paired"]))}


def connected_macs(run: Runner = _run) -> set[str]:
    return {mac for mac, _ in parse_devices(run(["devices", "Connected"]))}


def device_info(mac: str, run: Runner = _run) -> dict[str, str]:
    return parse_info(run(["info", mac]))


def scan(seconds: int = 8, spawn: Spawner = _spawn) -> None:
    """Kick a timed discovery in the background (non-blocking)."""
    spawn(["--timeout", str(seconds), "scan", "on"])


def connect(mac: str, run: Runner = _run) -> str:
    return run(["connect", mac])


def disconnect(mac: str, run: Runner = _run) -> str:
    return run(["disconnect", mac])


def remove(mac: str, run: Runner = _run) -> str:
    return run(["remove", mac])


def pair_command(mac: str) -> str:
    """Shell for interactive pair+trust+connect of *mac*, for the HMI terminal.

    Pairing a keyboard needs an **agent** in a **persistent** bluetoothctl
    session — a one-shot ``bluetoothctl pair`` has no agent and fails auth. This
    feeds one kept-alive session (the ``sleep``s hold stdin open through the
    passkey exchange): register a ``KeyboardDisplay`` agent, pair, then trust +
    connect. A keyboard's passkey is DISPLAYED here — type it on the keyboard +
    Enter; no deck keyboard needed.
    """
    return (
        f"echo 'Pairing {mac} - if a passkey appears, type it on the device + Enter.'; echo; "
        "{ echo 'power on'; echo 'pairable on'; echo 'agent KeyboardDisplay'; "
        f"echo 'default-agent'; sleep 1; echo 'pair {mac}'; "
        # poll for pairing (breaks early on 'just works', waits for a passkey)
        f"for i in $(seq 1 30); do bluetoothctl info {mac} 2>/dev/null | grep -q 'Paired: yes' "
        "&& break; sleep 1; done; "
        f"echo 'trust {mac}'; echo 'connect {mac}'; sleep 2; echo 'quit'; }} | bluetoothctl; "
        f"echo; if bluetoothctl info {mac} 2>/dev/null | grep -q 'Connected: yes'; "
        "then echo 'CONNECTED - Back to return.'; else echo 'Not connected - Back to return.'; fi"
    )


def device_kind(name: str, info: dict[str, str] | None = None) -> str:
    """A coarse icon hint from the device Icon/name (keyboard/mouse/audio/phone)."""
    icon = (info or {}).get("icon", "").lower()
    hay = f"{icon} {name}".lower()
    if "keyboard" in hay:
        return "keyboard"
    if "mouse" in hay or "pointing" in hay:
        return "mouse"
    if "audio" in hay or "headset" in hay or "headphone" in hay or "speaker" in hay:
        return "audio"
    if "phone" in hay:
        return "phone"
    return "device"
