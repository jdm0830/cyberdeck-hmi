# CyberDeckOS — Tool Catalog

"""Map the Explore tools to apt packages and report install status.

Derives the catalog from the menu tree itself (no duplication): every
``command`` item's primary executable becomes a :class:`ToolEntry` grouped under
its category submenu. Used to grey out missing tools and to drive the install
wizard.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..models import MenuItem
from ..utils.paths import extract_executable, resolve_exec_path

# Binary -> Debian/Kali apt package, only where they differ from the binary name
# or one package provides several tools. Anything not listed defaults to the
# binary name.
TOOL_PACKAGES: dict[str, str] = {
    # Radio / SDR
    "rtl_433": "rtl-433",
    "rtl_power": "rtl-sdr",
    "rtl_test": "rtl-sdr",
    "rtl_fm": "rtl-sdr",
    "hackrf_info": "hackrf",
    "dump1090-fa": "dump1090-fa",
    # Net tools (one package provides several binaries)
    "ifconfig": "net-tools",
    "netstat": "net-tools",
    "route": "net-tools",
    "arp": "net-tools",
    "mtr": "mtr-tiny",
    "iptraf-ng": "iptraf-ng",
    "nethogs": "nethogs",
    "iftop": "iftop",
    "nmtui": "network-manager",
    "iw": "iw",
    "ncat": "ncat",
    # DNS (dnsutils provides dig/host/nslookup on Debian)
    "dig": "dnsutils",
    "host": "dnsutils",
    "nslookup": "dnsutils",
    # Wireless
    "airmon-ng": "aircrack-ng",
    "airodump-ng": "aircrack-ng",
    "aircrack-ng": "aircrack-ng",
    # Sniff / spoof
    "tshark": "tshark",
    "tcpdump": "tcpdump",
    "ettercap": "ettercap-text-only",
    "arpspoof": "dsniff",
    # Exploitation
    "msfconsole": "metasploit-framework",
    "msfvenom": "metasploit-framework",
    "searchsploit": "exploitdb",
    "setoolkit": "set",
    "beef-xss": "beef-xss",
    # Recon
    "theHarvester": "theharvester",
    # Forensics
    "exiftool": "libimage-exiftool-perl",
    "bulk_extractor": "bulk-extractor",
    "ddrescue": "gddrescue",
    # Reversing
    "r2": "radare2",
    "rabin2": "radare2",
    "objdump": "binutils",
    # Bluetooth (bluez provides several)
    "bluetoothctl": "bluez",
    "btmon": "bluez",
    "hciconfig": "bluez",
    "hcitool": "bluez",
    "l2ping": "bluez",
    "sdptool": "bluez",
    # System
    "sensors": "lm-sensors",
    "i2cdetect": "i2c-tools",
    "candump": "can-utils",
    "cansniffer": "can-utils",
    "sigrok-cli": "sigrok-cli",
    "picocom": "picocom",
    "minicom": "minicom",
    "screen": "screen",
    "avrdude": "avrdude",
    "flashrom": "flashrom",
    "openocd": "openocd",
    "ranger": "ranger",
    "nnn": "nnn",
    "mc": "mc",
    "ncdu": "ncdu",
    "bat": "bat",
    "hexyl": "hexyl",
    "xxd": "xxd",
    "tree": "tree",
    "cgps": "gpsd-clients",
    "gpsmon": "gpsd-clients",
    "gpspipe": "gpsd-clients",
    "gpsd": "gpsd",
    "nvim": "neovim",
    "micro": "micro",
    "ninvaders": "ninvaders",
    "bastet": "bastet",
    "nsnake": "nsnake",
    "2048": "2048",
    "moon-buggy": "moon-buggy",
    "pacman4console": "pacman4console",
    "greed": "greed",
    "curseofwar": "curseofwar",
    "asciiquarium": "asciiquarium",
    "sl": "sl",
    "qrencode": "qrencode",
    "zbarcam": "zbar-tools",
    "zbarimg": "zbar-tools",
    "wordlists": "wordlists",
}


def package_for(binary: str) -> str:
    return TOOL_PACKAGES.get(binary, binary)


@dataclass(frozen=True)
class Install:
    """How to install a tool.

    kind: ``apt`` | ``pipx`` | ``npm`` | ``go``.
    spec: apt package / pip name or ``git+url`` / npm package / go module path.
    bin:  binary name (used to symlink ``go install`` output onto PATH).
    """

    kind: str
    spec: str
    bin: str = ""


# Tools we install from pip/pipx/npm/go instead of apt — these track upstream
# git and avoid the flaky distro repos. ``pipx`` accepts a PyPI name or a
# ``git+https://…`` URL (latest from source); ``go install …@latest`` builds from
# git. Anything NOT listed here falls back to apt (TOOL_PACKAGES).
TOOL_INSTALL: dict[str, Install] = {
    # Python (pipx — isolated, on PATH, easy to upgrade)
    "wfuzz": Install("pipx", "wfuzz"),
    "wapiti": Install("pipx", "wapiti3"),
    "mitmproxy": Install("pipx", "mitmproxy"),
    "hashid": Install("pipx", "hashid"),
    "theHarvester": Install("pipx", "theHarvester"),
    "dnsrecon": Install("pipx", "dnsrecon"),
    "sqlmap": Install("pipx", "git+https://github.com/sqlmapproject/sqlmap"),
    "commix": Install("pipx", "git+https://github.com/commixproject/commix"),
    # Go (go install @latest = build current git tip, then symlink onto PATH)
    "ffuf": Install("go", "github.com/ffuf/ffuf/v2", "ffuf"),
    "gobuster": Install("go", "github.com/OJ/gobuster/v3", "gobuster"),
    "bettercap": Install("go", "github.com/bettercap/bettercap", "bettercap"),
    "esptool": Install("pipx", "esptool"),
    "esptool.py": Install("pipx", "esptool"),
}


def install_for(binary: str) -> Install:
    """Preferred install method for *binary* (pipx/go/npm beat apt)."""
    return TOOL_INSTALL.get(binary) or Install("apt", package_for(binary))


@dataclass
class ToolEntry:
    label: str
    binary: str
    package: str
    installed: bool
    install: Install


def build_install_script(installs: list[Install]) -> str:
    """Build one bash script that installs *installs*, grouped by method.

    apt is batched; pipx/go run per-tool (with a one-time bootstrap of pipx/go);
    go binaries are symlinked onto PATH. Failures don't abort the rest so a flaky
    package doesn't block the others.
    """
    apt = sorted({i.spec for i in installs if i.kind == "apt"})
    pipx = sorted({i.spec for i in installs if i.kind == "pipx"})
    npm = sorted({i.spec for i in installs if i.kind == "npm"})
    go = sorted({(i.spec, i.bin) for i in installs if i.kind == "go"})

    lines = ["echo '== CyberDeckOS tool install =='"]
    if apt:
        lines.append("echo '--- apt ---'")
        lines.append("sudo apt-get update || true")
        lines.append("sudo apt-get install -y " + " ".join(apt) + " || true")
    if pipx:
        lines.append("echo '--- pipx ---'")
        lines.append(
            "command -v pipx >/dev/null || sudo apt-get install -y pipx || "
            "python3 -m pip install --user pipx"
        )
        for spec in pipx:
            lines.append(f"pipx install {spec} || pipx install --force {spec} || true")
    if npm:
        lines.append("echo '--- npm ---'")
        lines.append("command -v npm >/dev/null || sudo apt-get install -y npm")
        lines.append("sudo npm install -g " + " ".join(npm) + " || true")
    if go:
        lines.append("echo '--- go ---'")
        lines.append("command -v go >/dev/null || sudo apt-get install -y golang")
        for module, binary in go:
            lines.append(
                f"go install {module}@latest && "
                f'sudo ln -sf "$(go env GOPATH)/bin/{binary}" /usr/local/bin/{binary} || true'
            )
    lines.append("echo; echo 'Done. Press any key to return.'; read -n1 -rs || true")
    return "\n".join(lines)


def catalog_from_items(items: list[MenuItem]) -> list[tuple[str, list[ToolEntry]]]:
    """Walk a menu tree → ``[(category_label, [ToolEntry, …]), …]`` in order."""
    groups: dict[str, list[ToolEntry]] = {}
    order: list[str] = []
    seen: set[tuple[str, str]] = set()

    def walk(node_items: list[MenuItem], category: str) -> None:
        for it in node_items:
            if it.type == "submenu":
                walk(it.items, it.label)
            elif it.type == "command":
                exe = extract_executable(it.exec or "")
                if not exe:
                    continue
                binary = Path(exe).name
                key = (category, binary)
                if key in seen:
                    continue
                seen.add(key)
                if category not in groups:
                    groups[category] = []
                    order.append(category)
                groups[category].append(
                    ToolEntry(
                        label=it.label,
                        binary=binary,
                        package=package_for(binary),
                        installed=resolve_exec_path(exe) is not None,
                        install=install_for(binary),
                    )
                )

    walk(items, "General")
    return [(cat, groups[cat]) for cat in order]
