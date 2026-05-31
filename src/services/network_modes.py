# CyberDeckOS — Network Modes

"""Turn the deck's radios + two ethernet ports into a hotspot / inline tap.

Modes (each builds a self-contained bash script the UI runs in a terminal so the
user sees output + any sudo prompt):

- **hotspot**  — share the deck's uplink to Wi-Fi clients (NetworkManager AP).
- **share**    — share the uplink out a wired port (DHCP+NAT via NM ``ipv4.method shared``).
- **bridge**   — transparently bridge the two ethernet ports and sit INLINE on the
                 wire. ``sniff`` captures with tcpdump on the bridge; ``mitm`` runs
                 bettercap on it. The bridge has no IP (stealth pass-through), so a
                 device plugged "behind" the deck keeps working while you inspect.
- **off**      — tear everything down and restore.

Interface detection + the script builders are pure/testable; nothing here runs a
command itself.
"""

from __future__ import annotations

import shlex
from pathlib import Path

SYS_NET = Path("/sys/class/net")
BRIDGE = "cdbr0"  # our bridge name (distinct so teardown never touches others)
SHARE_CON = "cd-share"  # NM connection name for wired sharing
HOTSPOT_CON = "Hotspot"  # NM's default hotspot connection name

SSID_DEFAULT = "CyberDeck"
PASS_DEFAULT = "cyberdeck1234"  # WPA needs >= 8 chars; change in the UI/config
LAN_GW = "10.42.0.1"

MODES = ["hotspot", "share", "bridge-sniff", "bridge-mitm", "off"]
MODE_LABELS = {
    "hotspot": "Wi-Fi Hotspot",
    "share": "Share → Ethernet",
    "bridge-sniff": "Bridge + Sniff",
    "bridge-mitm": "Bridge + MITM",
    "off": "Off / Restore",
}


# --------------------------------------------------------------------------- #
# Interface detection (pure helper + reader)
# --------------------------------------------------------------------------- #


def ethernet_ifaces_from(entries: list[tuple[str, bool, bool, bool, str]]) -> list[str]:
    """Filter ``(name, has_device, is_wireless, is_bridge, type_str)`` to real
    wired ports (physical ethernet, not lo/wifi/bridge/virtual)."""
    out = []
    for name, has_device, is_wireless, is_bridge, type_str in entries:
        if name == "lo" or is_wireless or is_bridge or name == BRIDGE:
            continue
        if type_str != "1":  # ARPHRD_ETHER
            continue
        if not has_device:  # veth/tun/docker have no backing device
            continue
        out.append(name)
    return sorted(out)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def list_ethernet_ifaces() -> list[str]:
    if not SYS_NET.is_dir():
        return []
    entries = []
    for p in sorted(SYS_NET.iterdir()):
        entries.append(
            (
                p.name,
                (p / "device").exists(),
                (p / "wireless").exists(),
                (p / "bridge").exists(),
                _read(p / "type"),
            )
        )
    return ethernet_ifaces_from(entries)


def list_wifi_ifaces() -> list[str]:
    if not SYS_NET.is_dir():
        return []
    return sorted(p.name for p in SYS_NET.iterdir() if (p / "wireless").exists())


# --------------------------------------------------------------------------- #
# Script builders (pure)
# --------------------------------------------------------------------------- #


def _q(s: str) -> str:
    return shlex.quote(s)


def hotspot_script(wlan: str, ssid: str = SSID_DEFAULT, password: str = PASS_DEFAULT) -> str:
    return "\n".join(
        [
            "echo '== Wi-Fi Hotspot =='",
            "command -v nmcli >/dev/null || { echo 'NetworkManager (nmcli) required'; exit 1; }",
            "sudo nmcli radio wifi on",
            f"sudo nmcli device wifi hotspot ifname {_q(wlan)} ssid {_q(ssid)} "
            f"password {_q(password)}",
            f"echo; echo 'Hotspot up on {wlan}: SSID={ssid}  pass={password}'",
            "echo 'Leave it running. Use Net Modes -> Off to stop.'",
            "echo; read -n1 -rsp 'Press any key to return...' || true",
        ]
    )


def share_script(lan: str) -> str:
    """Share the uplink out *lan* via NM's shared mode (DHCP + NAT)."""
    return "\n".join(
        [
            "echo '== Share uplink -> ethernet =='",
            "command -v nmcli >/dev/null || { echo 'NetworkManager (nmcli) required'; exit 1; }",
            f"sudo nmcli connection delete {SHARE_CON} 2>/dev/null || true",
            f"sudo nmcli connection add type ethernet con-name {SHARE_CON} ifname {_q(lan)} "
            "ipv4.method shared",
            f"sudo nmcli connection up {SHARE_CON}",
            f"echo; echo 'Sharing uplink out {lan} (NAT + DHCP, gateway {LAN_GW}).'",
            "echo 'Plug a device into that port. Net Modes -> Off to stop.'",
            "echo; read -n1 -rsp 'Press any key to return...' || true",
        ]
    )


def bridge_script(a: str, b: str, action: str = "sniff") -> str:
    """Bridge *a*+*b* transparently and inspect. action: 'sniff' | 'mitm' | 'none'."""
    setup = [
        "echo '== Transparent bridge (inline) =='",
        f"sudo ip link add name {BRIDGE} type bridge 2>/dev/null || true",
        # Bridge must forward, not filter, to be a clean inline tap.
        f"echo 0 | sudo tee /sys/class/net/{BRIDGE}/bridge/stp_state >/dev/null 2>&1 || true",
        f"sudo ip link set {_q(a)} master {BRIDGE}",
        f"sudo ip link set {_q(b)} master {BRIDGE}",
        f"sudo ip link set {_q(a)} up",
        f"sudo ip link set {_q(b)} up",
        f"sudo ip link set {BRIDGE} up",
        f"echo 'Bridging {a} <-> {b} (no IP on bridge = stealth pass-through).'",
    ]
    if action == "mitm":
        setup += [
            "command -v bettercap >/dev/null || { echo 'bettercap not installed'; "
            "read -n1 -rs; exit 1; }",
            f"echo 'Starting bettercap on {BRIDGE} (Ctrl-C to stop; bridge stays up).'",
            f"sudo bettercap -iface {BRIDGE}",
        ]
    elif action == "sniff":
        setup += [
            "command -v tcpdump >/dev/null || { echo 'tcpdump not installed'; read -n1 -rs; exit 1; }",
            f"echo 'Capturing on {BRIDGE} (Ctrl-C to stop; bridge stays up).'",
            f"sudo tcpdump -i {BRIDGE} -n",
        ]
    else:
        setup += ["echo; read -n1 -rsp 'Press any key to return...' || true"]
    return "\n".join(setup)


def stop_script() -> str:
    return "\n".join(
        [
            "echo '== Stop network modes / restore =='",
            f"sudo nmcli connection down {HOTSPOT_CON} 2>/dev/null || true",
            f"sudo nmcli connection delete {SHARE_CON} 2>/dev/null || true",
            f"if ip link show {BRIDGE} >/dev/null 2>&1; then",
            f"  for i in $(ls /sys/class/net/{BRIDGE}/brif 2>/dev/null); do "
            f'sudo ip link set "$i" nomaster; done',
            f"  sudo ip link del {BRIDGE}",
            "fi",
            "echo 'Restored. Bringing managed interfaces back up...'",
            "sudo nmcli networking off && sudo nmcli networking on 2>/dev/null || true",
            "echo; read -n1 -rsp 'Press any key to return...' || true",
        ]
    )


def build_script(mode: str, *, wlan: str, eth_a: str, eth_b: str, uplink_lan: str) -> str:
    """Pick the script for *mode* given chosen interfaces."""
    if mode == "hotspot":
        return hotspot_script(wlan)
    if mode == "share":
        return share_script(uplink_lan)
    if mode == "bridge-sniff":
        return bridge_script(eth_a, eth_b, "sniff")
    if mode == "bridge-mitm":
        return bridge_script(eth_a, eth_b, "mitm")
    return stop_script()


def current_status() -> str:
    """Best-effort one-liner of what's currently active."""
    if (SYS_NET / BRIDGE).exists():
        return f"bridge {BRIDGE} active (inline)"
    # NM connections are the source of truth for hotspot/share; cheap file checks
    # can't see them, so just report the bridge + leave the rest to the UI.
    return "idle"
