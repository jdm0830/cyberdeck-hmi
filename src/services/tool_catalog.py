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
    # Core Linux utilities. These are NOT named after their binary — they ship in
    # a utility package that provides many of them at once, so one entry here
    # covers several tools and none of them ever needs a separate install. Left
    # unmapped they fell through to package_for()'s binary-name default and the
    # deck tried to `apt-get install df`, which has no candidate on Debian.
    "base64": "coreutils",
    "df": "coreutils",
    "du": "coreutils",
    "ip": "iproute2",
    "ss": "iproute2",
    "dmesg": "util-linux",
    "lsblk": "util-linux",
    "journalctl": "systemd",
    "ping": "iputils-ping",
    # Debian names that differ from the upstream/Kali ones
    "ipython": "ipython3",
    "nethack": "nethack-console",
    "tldr": "tealdeer",
    # Radio / SDR
    "rtl_433": "rtl-433",
    "rtl_power": "rtl-sdr",
    "rtl_test": "rtl-sdr",
    "rtl_fm": "rtl-sdr",
    "hackrf_info": "hackrf",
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
    # DNS — one package provides dig/host/nslookup. Debian renamed dnsutils to
    # bind9-dnsutils; the old name is a transitional package with no candidate
    # on trixie, so it must be the real one here.
    "dig": "bind9-dnsutils",
    "host": "bind9-dnsutils",
    "nslookup": "bind9-dnsutils",
    "dnsutils": "bind9-dnsutils",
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


# Distros that rename a binary on install. Without this the tool is installed but
# invisible: the badge says "·get", the install flow offers a package that is
# already there, and running it fails with "command not found".
BINARY_ALIASES: dict[str, tuple[str, ...]] = {
    # Debian ships bat as batcat — the name `bat` collides with bacula-console.
    "bat": ("batcat",),
    # python3-ipython installs the versioned name only.
    "ipython": ("ipython3",),
    # On PyPI the hash-identifier project is published as "hash-id".
    "hash-identifier": ("hash-id",),
}


def resolve_binary(binary: str) -> str | None:
    """The name actually present on PATH for *binary* (itself or an alias)."""
    from shutil import which

    for candidate in (binary, *BINARY_ALIASES.get(binary, ())):
        if which(candidate):
            return candidate
    return None


@dataclass(frozen=True)
class Install:
    """How to install a tool.

    kind: ``apt`` | ``pipx`` | ``npm`` | ``go`` | ``binary`` | ``gem`` |
          ``script`` | ``git`` | ``manual``.
          ``binary`` = an upstream prebuilt release fetched by
          ``a7s-cyberdeck/deploy/install-binaries.sh`` (version pinned there).
    spec: apt package / pip name or ``git+url`` / npm package / go module path.
          For ``manual`` it is a short human reason, shown instead of an offer.
    bin:  binary name (used to symlink ``go install`` output onto PATH).
    """

    kind: str
    spec: str
    bin: str = ""


# Tools with no sane automated install on this deck. They are NOT offered as a
# one-tap install — the UI shows the reason instead of failing halfway through.
# Keep this list short and justified; it is an admission, not a dumping ground.
# Tools with no automated install path on a Debian-only deck. They are no longer
# listed in src/toolkit.py (a dead tile costs a slot on a 320x240 grid), but the
# knowledge is kept here deliberately: it records WHY each one is absent, and it
# keeps working if any of them is referenced again — by a custom cyberdeck.yaml,
# a future toolkit entry, or a deck that has them installed by hand.
MANUAL_INSTALL: dict[str, str] = {
    "msfconsole": "Kali-only - not in Debian",
    "msfvenom": "Kali-only - not in Debian",
    "beef-xss": "Kali-only - not in Debian",
    "setoolkit": "Kali-only - not in Debian",
    "responder": "Kali-only - not in Debian",
    "theHarvester": "PyPI name is a squatted 0.0.1; real one needs Kali's Python stack",
    "kismet": "needs its own upstream repo",
    "dump1090-fa": "needs FlightAware's own repo",
    "asciiquarium": "not packaged for Debian trixie",
    "wordlists": "needs kali-defaults",
}


# Tools we install from pip/pipx/npm/go instead of apt — these track upstream
# git and avoid the flaky distro repos. ``pipx`` accepts a PyPI name or a
# ``git+https://…`` URL (latest from source); ``go install …@latest`` builds from
# git. Anything NOT listed here falls back to apt (TOOL_PACKAGES).
TOOL_INSTALL: dict[str, Install] = {
    # Python (pipx — isolated, on PATH, easy to upgrade)
    # wfuzz is packaged; via pipx it tries to build pycurl from source and fails
    # on the C compile even with libcurl headers present.
    "wfuzz": Install("apt", "wfuzz"),
    "wapiti": Install("pipx", "wapiti3"),
    "mitmproxy": Install("pipx", "mitmproxy"),
    "hashid": Install("pipx", "hashid"),
    # NOT pipx: "theHarvester" on PyPI is a squatted placeholder at 0.0.1 with no
    # console script. Kali packages the real 4.x, but it needs a newer Python
    # stack (aiodns>=4, aiohttp>=3.13, bs4>=4.14) than Debian trixie ships, and
    # the Kali pin deliberately refuses to pull those over Debian's.
    "theHarvester": Install("manual", "needs Kali's Python stack - install in a venv"),
    "dnsrecon": Install("pipx", "dnsrecon"),
    # Re-homed off Kali onto upstream sources by
    # a7s-cyberdeck/deploy/install-binaries.sh. Two are newer than Kali shipped.
    "ropper": Install("pipx", "ropper"),
    "hash-identifier": Install("pipx", "hash-id"),
    "wpscan": Install("gem", "wpscan"),
    "enum4linux": Install("script", "enum4linux.pl from CiscoCXSecurity"),
    "searchsploit": Install("git", "gitlab.com/exploit-database/exploitdb"),
    # The sqlmap git tree has no setup.py/pyproject.toml, so pipx cannot install
    # it at all; it is a script tree. Debian packages it properly.
    "sqlmap": Install("apt", "sqlmap"),
    "commix": Install("pipx", "git+https://github.com/commixproject/commix"),
    # NOT go. Installing a ~600 MB Go toolchain on a 4 GB deck to build tools
    # that upstream already publishes as static arm64 binaries is the wrong
    # trade; deploy/install-binaries.sh fetches pinned releases instead. And
    # bettercap needs no third source at all — Debian packages it.
    "ffuf": Install("binary", "ffuf", "ffuf"),
    "gobuster": Install("binary", "gobuster", "gobuster"),
    "bettercap": Install("apt", "bettercap"),
    "esptool": Install("pipx", "esptool"),
    "esptool.py": Install("pipx", "esptool"),
}


def install_for(binary: str) -> Install:
    """Preferred install method for *binary* (manual beats pipx/go/npm beats apt)."""
    if binary in MANUAL_INSTALL:
        return Install("manual", MANUAL_INSTALL[binary])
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
    manual = sorted({i.spec for i in installs if i.kind == "manual"})

    lines = ["echo '== CyberDeckOS tool install =='"]
    if manual:
        # Say so up front rather than let the user watch a run that was never
        # going to install these.
        lines.append("echo '--- skipped (no automated install) ---'")
        lines.extend(f"echo '  {reason}'" for reason in manual)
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
