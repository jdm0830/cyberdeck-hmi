# CyberDeckOS — Network Info

"""Lightweight network status for the status bar (no external deps).

Pure ``parse_*`` helpers (unit-testable) plus thin readers that tolerate a
missing network. The primary IP is found by opening a UDP socket toward a public
address — this only sets the kernel's default-route source, it sends nothing.
"""

from __future__ import annotations

import socket
from pathlib import Path

PROC_ROUTE = Path("/proc/net/route")
PROC_WIRELESS = Path("/proc/net/wireless")


def parse_default_iface(route_text: str) -> str | None:
    """Return the default-route interface from ``/proc/net/route`` text."""
    for line in route_text.splitlines()[1:]:
        f = line.split()
        if len(f) >= 8 and f[1] == "00000000":  # Destination 0.0.0.0 = default
            return f[0]
    return None


def parse_wireless_ifaces(wireless_text: str) -> set[str]:
    """Interface names that appear in ``/proc/net/wireless`` (i.e. are Wi-Fi)."""
    out: set[str] = set()
    for line in wireless_text.splitlines()[2:]:
        name, _, _ = line.partition(":")
        if name.strip():
            out.add(name.strip())
    return out


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def primary_ip() -> str | None:
    """Best-effort primary outbound IPv4 address (no traffic is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def default_iface() -> str | None:
    return parse_default_iface(_read(PROC_ROUTE))


def wifi_ssid(iface: str | None) -> str | None:
    """Read the associated SSID for *iface*, if the helper is available."""
    if not iface:
        return None
    try:
        import subprocess

        out = subprocess.run(
            ["iwgetid", "-r", iface],
            capture_output=True,
            text=True,
            timeout=1,
        )
        ssid = out.stdout.strip()
        return ssid or None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def network_status() -> str:
    """Short status string: ``"<ssid|iface> <ip>"`` or ``"offline"``."""
    ip = primary_ip()
    if not ip:
        return "offline"
    iface = default_iface()
    wireless = parse_wireless_ifaces(_read(PROC_WIRELESS))
    if iface and iface in wireless:
        ssid = wifi_ssid(iface)
        return f"{ssid or iface} {ip}"
    return f"{iface or 'net'} {ip}"


def is_wifi() -> bool:
    iface = default_iface()
    return bool(iface and iface in parse_wireless_ifaces(_read(PROC_WIRELESS)))
