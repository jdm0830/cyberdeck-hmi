# CyberDeckOS — Network Info

"""Lightweight network status for the status bar (no external deps).

Pure ``parse_*`` helpers (unit-testable) plus thin readers that tolerate a
missing network. The primary IP is found by opening a UDP socket toward a public
address — this only sets the kernel's default-route source, it sends nothing.
"""

from __future__ import annotations

import socket
from dataclasses import dataclass
from pathlib import Path

PROC_ROUTE = Path("/proc/net/route")
PROC_WIRELESS = Path("/proc/net/wireless")
NET_CLASS = Path("/sys/class/net")

# Icon per interface kind — the status bar and network screen both loop over the
# live interfaces and pick from here, so adding a kind is a one-line change.
# Ethernet = 🖧 (the wired-LAN glyph), NOT a power plug.
KIND_ICON = {"wifi": "≋", "ethernet": "⊞", "other": "∞"}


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


# --------------------------------------------------------------------------- #
# Dynamic interface enumeration — the status bar + network screen loop over this
# instead of hard-coding wifi / eth1 / eth2.
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class NetIface:
    """One network interface as the UI cares about it."""

    name: str
    kind: str  # "wifi" | "ethernet" | "other"
    ip: str | None
    up: bool
    ssid: str | None = None
    mac: str | None = None
    ipv6: str | None = None

    @property
    def icon(self) -> str:
        return KIND_ICON.get(self.kind, KIND_ICON["other"])

    @property
    def label(self) -> str:
        """SSID for associated Wi-Fi, else the kernel name."""
        return self.ssid or self.name


def parse_ip_addr(text: str) -> dict[str, str]:
    """Map iface -> first IPv4 from ``ip -o -4 addr show`` output.

    Line shape: ``2: wlp194s0    inet 192.168.220.236/24 brd … scope global …``
    """
    out: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[2] == "inet":
            out.setdefault(parts[1], parts[3].split("/", 1)[0])
    return out


def parse_ip6_addr(text: str) -> dict[str, str]:
    """Map iface -> preferred IPv6 from ``ip -o -6 addr show`` output.

    A global-scope address wins over a link-local ``fe80::`` one when both exist.
    Line shape: ``2: wlp194s0    inet6 2001:db8::1/64 scope global …``
    """
    first: dict[str, str] = {}
    global_: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.split()
        if "inet6" not in parts:
            continue
        i = parts.index("inet6")
        if i + 1 >= len(parts) or len(parts) < 2:
            continue
        iface = parts[1]
        addr = parts[i + 1].split("/", 1)[0]
        first.setdefault(iface, addr)
        if "global" in parts:
            global_.setdefault(iface, addr)
    return {**first, **global_}  # global scope overrides link-local


def build_interfaces(
    names: list[str],
    ips: dict[str, str],
    wireless: set[str],
    operstates: dict[str, str],
    physical: set[str],
    macs: dict[str, str] | None = None,
    ipv6s: dict[str, str] | None = None,
) -> list[NetIface]:
    """Pure classifier: fold the raw readings into NetIface rows (no SSID yet).

    Loopback and virtual (docker/veth/bridge — anything without a physical
    ``device``) interfaces are dropped so the UI shows only real links.
    """
    macs = macs or {}
    ipv6s = ipv6s or {}
    out: list[NetIface] = []
    for name in names:
        if name == "lo" or name not in physical:
            continue
        kind = "wifi" if name in wireless else "ethernet"
        ip = ips.get(name)
        up = operstates.get(name, "") == "up" or ip is not None
        mac = macs.get(name) or None
        out.append(NetIface(name=name, kind=kind, ip=ip, up=up, mac=mac, ipv6=ipv6s.get(name)))
    return out


def _ip_addr_text(family: str = "-4") -> str:
    try:
        import subprocess

        out = subprocess.run(
            ["ip", "-o", family, "addr", "show"],
            capture_output=True,
            text=True,
            timeout=1,
        )
        return out.stdout
    except Exception:  # noqa: BLE001 - status bar must never crash
        return ""


def list_interfaces() -> list[NetIface]:
    """Enumerate the device's real network interfaces, dynamically.

    Reads ``/sys/class/net`` for the interface list + kind + link state and
    ``ip`` for addresses, then fills the SSID for any associated Wi-Fi.
    """
    try:
        names = sorted(p.name for p in NET_CLASS.iterdir())
    except OSError:
        return []
    ips = parse_ip_addr(_ip_addr_text("-4"))
    ipv6s = parse_ip6_addr(_ip_addr_text("-6"))
    wireless = {n for n in names if (NET_CLASS / n / "wireless").exists()}
    physical = {n for n in names if (NET_CLASS / n / "device").exists()}
    operstates = {n: _read(NET_CLASS / n / "operstate").strip() for n in names}
    macs = {n: _read(NET_CLASS / n / "address").strip() for n in names}

    ifaces = build_interfaces(names, ips, wireless, operstates, physical, macs, ipv6s)
    # Fill SSID for Wi-Fi that's up (one iwgetid per associated radio); keep the
    # MAC/IPv6 already resolved by build_interfaces.
    return [
        NetIface(
            i.name,
            i.kind,
            i.ip,
            i.up,
            wifi_ssid(i.name) if i.kind == "wifi" and i.up else None,
            i.mac,
            i.ipv6,
        )
        for i in ifaces
    ]


def status_icons() -> str:
    """Space-joined icons for the status bar: 🌐 (internet) + one per live link."""
    icons: list[str] = []
    if primary_ip() is not None:
        icons.append("⊕")  # online (globe emoji -> "?" on the fbterm panel font)
    icons.extend(i.icon for i in list_interfaces() if i.up)
    return " ".join(icons) if icons else "✖"
