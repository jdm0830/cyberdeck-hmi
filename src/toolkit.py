# CyberDeckOS — Pentester Toolkit

"""The Explore menu's tool catalogue, as compact data.

Each entry is ``(category_id, label, icon, [(tool_slug, label, exec), …])``.
``build_explore()`` turns it into the submenu tree the menu renders. Tools that
aren't installed are greyed out automatically (see ``MenuGrid``) and can be
fetched from the Get Started ▸ Install Tools wizard.

Convention for the ``exec`` strings (resistive deck has no easy text entry):
- interactive TUIs launch directly (msfconsole, nmtui, recon-ng, …);
- read-only info launches through a pager: ``bash -c "<cmd> | less"``;
- scanners use a safe LAN/localhost default so they do something useful;
- reference-only tools open their ``--help`` in a pager.
Edit freely — it's just data. The first token (after sudo / bash -c) is what's
checked for "installed", and mapped to an apt package in ``tool_catalog``.
"""

from __future__ import annotations

from .models import MenuItem


def _info(cmd: str) -> str:
    """Run a quick command and keep its output on screen via a pager."""
    return f'bash -c "{cmd} | less -R"'


# fmt: off
TOOLKIT: list[tuple[str, str, str, list[tuple[str, str, str]]]] = [
    ("recon", "Recon", "🔍", [
        ("nmap", "nmap (LAN sweep)", "nmap -sn 192.168.1.0/24"),
        ("nmapsv", "nmap (services)", "nmap -sV -T4 127.0.0.1"),
        ("masscan", "masscan", _info("masscan --help 2>&1")),
        ("netdiscover", "netdiscover", "sudo netdiscover"),
        ("arpscan", "arp-scan (LAN)", "sudo arp-scan -l"),
        ("fping", "fping (sweep)", "fping -g 192.168.1.0/24"),
        ("nbtscan", "nbtscan (LAN)", "sudo nbtscan 192.168.1.0/24"),
        ("enum4linux", "enum4linux", _info("enum4linux -h 2>&1")),
        ("theharvester", "theHarvester", _info("theHarvester -h 2>&1")),
        ("reconng", "recon-ng", "recon-ng"),
        ("dmitry", "dmitry", _info("dmitry 2>&1")),
        ("whois", "whois", _info("whois example.com")),
    ]),
    ("dns", "DNS", "🌐", [
        ("dig", "dig (root NS)", "dig"),
        ("host", "host (localhost)", _info("host localhost")),
        ("nslookup", "nslookup", "nslookup"),
        ("dnsenum", "dnsenum", _info("dnsenum --help 2>&1")),
        ("dnsrecon", "dnsrecon", _info("dnsrecon -h 2>&1")),
        ("dnsmap", "dnsmap", _info("dnsmap 2>&1")),
        ("fierce", "fierce", _info("fierce -h 2>&1")),
        ("dnstracer", "dnstracer", _info("dnstracer 2>&1")),
    ]),
    ("net", "Net Tools", "🧰", [
        ("ifconfig", "ifconfig", _info("ifconfig -a")),
        ("netstat", "netstat", _info("netstat -tulpn")),
        ("route", "route", _info("route -n")),
        ("arp", "arp table", _info("arp -a")),
        ("ip", "ip addr", _info("ip -c a")),
        ("ss", "sockets (ss)", _info("ss -tulpn")),
        ("mtr", "mtr", "mtr 1.1.1.1"),
        ("traceroute", "traceroute", "traceroute 1.1.1.1"),
        ("nethogs", "nethogs", "sudo nethogs"),
        ("iftop", "iftop", "sudo iftop"),
        ("iptraf", "iptraf-ng", "sudo iptraf-ng"),
        ("ncat", "ncat (listen)", "ncat -lvnp 4444"),
        ("ping", "ping", "ping 1.1.1.1"),
    ]),
    ("web", "Web", "🕸", [
        ("nikto", "nikto", _info("nikto -Help 2>&1")),
        ("sqlmap", "sqlmap (wizard)", "sqlmap --wizard"),
        ("gobuster", "gobuster", _info("gobuster --help 2>&1")),
        ("dirb", "dirb", _info("dirb 2>&1")),
        ("ffuf", "ffuf", _info("ffuf -h 2>&1")),
        ("wfuzz", "wfuzz", _info("wfuzz --help 2>&1")),
        ("whatweb", "whatweb", _info("whatweb --help 2>&1")),
        ("wpscan", "wpscan", _info("wpscan --help 2>&1")),
        ("commix", "commix (wizard)", "commix --wizard"),
        ("wapiti", "wapiti", _info("wapiti -h 2>&1")),
    ]),
    ("passwords", "Passwords", "🔑", [
        ("hydra", "hydra", "hydra"),
        ("john", "john", "john"),
        ("hashcat", "hashcat", _info("hashcat --help 2>&1")),
        ("medusa", "medusa", _info("medusa -h 2>&1")),
        ("crunch", "crunch", _info("crunch 2>&1")),
        ("cewl", "cewl", _info("cewl --help 2>&1")),
        ("hashid", "hashid", "hashid"),
        ("hashidentifier", "hash-identifier", "hash-identifier"),
    ]),
    ("wifi", "Wi-Fi / Wireless", "📶", [
        ("nmtui", "nmtui (connect)", "sudo nmtui"),
        ("wavemon", "wavemon (signal)", "wavemon"),
        ("airmon", "airmon-ng", "sudo airmon-ng"),
        ("airodump", "airodump-ng", _info("airodump-ng --help 2>&1")),
        ("aircrack", "aircrack-ng", "aircrack-ng"),
        ("wifite", "wifite", "sudo wifite"),
        ("kismet", "kismet", "sudo kismet"),
        ("reaver", "reaver", _info("reaver -h 2>&1")),
        ("bully", "bully", _info("bully 2>&1")),
        ("mdk4", "mdk4", _info("mdk4 --help 2>&1")),
    ]),
    ("sniff", "Sniff / Spoof", "📡", [
        ("tshark", "tshark (Wireshark CLI)", "sudo tshark"),
        ("tcpdump", "tcpdump", "sudo tcpdump -i any -n"),
        ("ettercap", "ettercap (curses)", "sudo ettercap -C"),
        ("bettercap", "bettercap", "sudo bettercap"),
        ("responder", "responder", _info("responder -h 2>&1")),
        ("arpspoof", "arpspoof", _info("arpspoof 2>&1")),
        ("mitmproxy", "mitmproxy", "mitmproxy"),
        ("netsniff", "netsniff-ng", _info("netsniff-ng --help 2>&1")),
    ]),
    ("pentest", "Exploitation", "💥", [
        ("msf", "metasploit", "msfconsole"),
        ("msfvenom", "msfvenom", _info("msfvenom --help 2>&1")),
        ("searchsploit", "searchsploit", _info("searchsploit -h 2>&1")),
        ("setoolkit", "SET (toolkit)", "sudo setoolkit"),
        ("beef", "BeEF (XSS)", "beef-xss"),
    ]),
    ("forensics", "Forensics", "🔬", [
        ("binwalk", "binwalk", _info("binwalk --help 2>&1")),
        ("foremost", "foremost", _info("foremost -h 2>&1")),
        ("exiftool", "exiftool", _info("exiftool 2>&1")),
        ("steghide", "steghide", _info("steghide --help 2>&1")),
        ("scalpel", "scalpel", _info("scalpel -h 2>&1")),
        ("testdisk", "testdisk", "sudo testdisk"),
        ("ddrescue", "ddrescue", _info("ddrescue --help 2>&1")),
    ]),
    ("reversing", "Reversing", "🧩", [
        ("radare2", "radare2", _info("r2 -h 2>&1")),
        ("gdb", "gdb", "gdb"),
        ("ltrace", "ltrace", _info("ltrace --help 2>&1")),
        ("strace", "strace", _info("strace -h 2>&1")),
        ("objdump", "objdump", _info("objdump --help 2>&1")),
        ("ropper", "ropper", _info("ropper --help 2>&1")),
    ]),
    ("bt", "Bluetooth", "🔵", [
        ("btctl", "bluetoothctl", "bluetoothctl"),
        ("btmon", "btmon", "sudo btmon"),
        ("hciconfig", "hciconfig", _info("hciconfig -a")),
        ("hcitool", "hcitool scan", "sudo hcitool scan"),
        ("l2ping", "l2ping", _info("l2ping 2>&1")),
        ("sdptool", "sdptool browse", _info("sdptool browse 2>&1")),
    ]),
    ("radio", "Radio / SDR", "📡", [
        ("rtl433", "rtl_433 (ISM decode)", "rtl_433"),
        ("rtlpower", "rtl_power scan", "rtl_power -f 433M:435M:1k -i 1 -1 /dev/stdout"),
        ("rtltest", "rtl_test", "rtl_test"),
        ("hackrf", "hackrf_info", _info("hackrf_info 2>&1")),
        ("dump1090", "dump1090 (ADS-B)", "dump1090-fa --interactive"),
    ]),
    ("system", "System", "🖥", [
        ("htop", "htop", "htop"),
        ("btop", "btop", "btop"),
        ("iotop", "iotop", "sudo iotop"),
        ("lsof", "lsof", _info("sudo lsof")),
        ("dmesg", "dmesg", _info("dmesg")),
        ("journal", "journal (live)", "journalctl -f"),
        ("disks", "disk usage", _info("df -h; echo; lsblk")),
        ("sensors", "sensors", _info("sensors")),
    ]),
    ("hw", "Hardware", "🔧", [
        ("picocom", "picocom (serial)", _info("picocom --help 2>&1")),
        ("minicom", "minicom (serial)", "minicom"),
        ("screen", "screen (serial)", _info("screen --help 2>&1")),
        ("esptool", "esptool (chip id)", _info("esptool chip_id 2>&1")),
        ("esptoolpy", "esptool.py", _info("esptool.py --help 2>&1")),
        ("avrdude", "avrdude", _info("avrdude 2>&1")),
        ("flashrom", "flashrom (probe)", _info("flashrom --help 2>&1")),
        ("openocd", "openocd", _info("openocd --help 2>&1")),
        ("i2cdetect", "i2cdetect (buses)", "sudo i2cdetect -l"),
        ("candump", "candump (CAN)", "candump any"),
        ("cansniffer", "cansniffer", _info("cansniffer --help 2>&1")),
        ("sigrok", "sigrok-cli (scan)", _info("sigrok-cli --scan 2>&1")),
    ]),
    ("files", "Files", "📁", [
        ("ranger", "ranger", "ranger"),
        ("nnn", "nnn", "nnn"),
        ("mc", "Midnight Commander", "mc"),
        ("ncdu", "ncdu (disk usage)", "ncdu"),
        ("bat", "bat (cat)", _info("bat --help 2>&1")),
        ("hexyl", "hexyl (hex)", _info("hexyl --help 2>&1")),
        ("xxd", "xxd (hex)", _info("xxd -h 2>&1")),
        ("tree", "tree", _info("tree -L 2 /")),
    ]),
    ("gps", "GPS", "🛰", [
        ("cgps", "cgps (client)", "cgps"),
        ("gpsmon", "gpsmon (monitor)", "gpsmon"),
        ("gpspipe", "gpspipe (raw)", "gpspipe -r"),
        ("gpsd", "gpsd (start)", "sudo gpsd -N -D2 /dev/ttyUSB0"),
    ]),
    ("apps", "Apps & Editors", "📝", [
        ("vim", "vim", "vim"),
        ("nvim", "neovim", "nvim"),
        ("nano", "nano", "nano"),
        ("micro", "micro", "micro"),
        ("tmux", "tmux", "tmux"),
        ("fzf", "fzf (fuzzy find)", "fzf"),
        ("ranger", "ranger (file mgr)", "ranger"),
        ("jq", "jq", _info("jq --help 2>&1")),
        ("bat", "bat (cat clone)", _info("bat --help 2>&1")),
        ("tldr", "tldr (tar)", "tldr tar"),
        ("ipython", "ipython", "ipython"),
    ]),
    ("games", "Games", "🎮", [
        ("nethack", "nethack", "nethack"),
        ("ninvaders", "ninvaders", "ninvaders"),
        ("bastet", "bastet (tetris)", "bastet"),
        ("nsnake", "nsnake", "nsnake"),
        ("g2048", "2048", "2048"),
        ("moonbuggy", "moon-buggy", "moon-buggy"),
        ("pacman4console", "pacman4console", "pacman4console"),
        ("greed", "greed", "greed"),
        ("curseofwar", "curseofwar", "curseofwar"),
        ("asciiquarium", "asciiquarium", "asciiquarium"),
        ("cmatrix", "cmatrix", "cmatrix"),
        ("sl", "sl (steam loco)", "sl"),
    ]),
    ("qr", "QR & Encode", "🔳", [
        ("qrencode", "qrencode (text→QR)", _info("qrencode -t ANSIUTF8 'CyberDeckOS'")),
        ("zbarcam", "zbarcam (scan cam)", "zbarcam"),
        ("zbarimg", "zbarimg", _info("zbarimg --help 2>&1")),
        ("base64", "base64", _info("base64 --help 2>&1")),
        ("xxd", "xxd (hex dump)", _info("xxd --help 2>&1")),
    ]),
    ("wordlists", "Wordlists", "📚", [
        ("rockyou", "locate rockyou", _info("locate rockyou.txt 2>&1; ls -lh /usr/share/wordlists 2>&1")),
        ("wordlists", "wordlists (kali)", _info("wordlists 2>&1")),
        ("cewl", "cewl (ref)", _info("cewl --help 2>&1")),
    ]),
]
# fmt: on


def build_explore() -> list[MenuItem]:
    """Turn :data:`TOOLKIT` into the Explore submenu tree."""
    categories: list[MenuItem] = []
    for cat_id, label, icon, tools in TOOLKIT:
        items = [
            MenuItem(id=f"{cat_id}-{slug}", label=tlabel, type="command", exec=ex, terminal=True)
            for slug, tlabel, ex in tools
        ]
        categories.append(MenuItem(id=cat_id, label=label, icon=icon, type="submenu", items=items))
    return categories
