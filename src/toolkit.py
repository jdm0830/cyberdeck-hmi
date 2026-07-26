# CyberDeckOS — Pentester Toolkit

"""The Explore menu's tool catalogue, as compact data.

Each entry is ``(category_id, label, icon, [(slug, label, spec), …])`` where
*spec* is built by one of two helpers that also pick the run mode:

* :func:`cap` — **capture mode** (``terminal=False``). The command runs to
  completion and its output is shown in the linkified, scrollable
  :class:`~src.screens.command_output.CommandOutputScreen`, so every IP / MAC /
  host / port is tap-to-copy. Use for anything finite: info dumps, ``--help``
  references, one-shot scans, and *bounded* captures (``-c``/counts). The command
  is wrapped in ``bash -c`` so pipes / redirects / ``head`` work, and is tuned to
  read well on the 53×20 panel (brief flags, bounded length).
* :func:`term` — **interactive** (``terminal=True``). Hands the real terminal to
  the tool on the deck (htop, msfconsole, vim, live monitors…). There is no tty
  in the browser emulator, so those show a "run on the deck" notice there.

The first token (after ``sudo`` / ``bash -c``) is what's checked for "installed"
and mapped to a package in ``tool_catalog``. Edit freely — it's just data.
"""

from __future__ import annotations

from .models import MenuItem

# A spec is (exec_string, is_interactive).
Spec = tuple[str, bool]


def cap(cmd: str) -> Spec:
    """Capture-mode command: finite, shown as copyable output. Shell-wrapped."""
    return (f'bash -c "{cmd}"', False)


def term(cmd: str) -> Spec:
    """Interactive command: handed a real terminal on the deck."""
    return (cmd, True)


# fmt: off
TOOLKIT: list[tuple[str, str, str, list[tuple[str, str, Spec]]]] = [
    ("recon", "Recon", "🔍", [
        ("nmap", "nmap (LAN sweep)", cap("nmap -sn 192.168.1.0/24")),
        ("nmapsv", "nmap (services)", cap("nmap -sV -T4 -F --open 127.0.0.1")),
        ("masscan", "masscan (ref)", cap("masscan --help 2>&1 | head -n 30")),
        ("netdiscover", "netdiscover (live)", term("sudo netdiscover")),
        ("arpscan", "arp-scan (LAN)", cap("sudo arp-scan -l")),
        ("fping", "fping (alive)", cap("fping -a -g 192.168.1.0/24 2>/dev/null")),
        ("nbtscan", "nbtscan (LAN)", cap("sudo nbtscan 192.168.1.0/24")),
        ("enum4linux", "enum4linux (ref)", cap("enum4linux -h 2>&1 | head -n 30")),
        ("theharvester", "theHarvester (ref)", cap("theHarvester -h 2>&1 | head -n 30")),
        ("reconng", "recon-ng", term("recon-ng")),
        ("dmitry", "dmitry (ref)", cap("dmitry 2>&1 | head -n 25")),
        ("whois", "whois", cap("whois example.com 2>&1 | head -n 40")),
    ]),
    ("dns", "DNS", "🌐", [
        ("dig", "dig (A record)", cap("dig +noall +answer example.com A")),
        ("host", "host", cap("host example.com")),
        ("nslookup", "nslookup", cap("nslookup example.com")),
        ("dnsenum", "dnsenum (ref)", cap("dnsenum --help 2>&1 | head -n 30")),
        ("dnsrecon", "dnsrecon (ref)", cap("dnsrecon -h 2>&1 | head -n 30")),
        ("dnsmap", "dnsmap (ref)", cap("dnsmap 2>&1 | head -n 25")),
        ("fierce", "fierce (ref)", cap("fierce -h 2>&1 | head -n 30")),
        ("dnstracer", "dnstracer (ref)", cap("dnstracer 2>&1 | head -n 25")),
    ]),
    ("net", "Net Tools", "🧰", [
        ("ip", "ip addr (brief)", cap("ip -br addr")),
        ("iproute", "ip route", cap("ip route")),
        ("ifconfig", "ifconfig (addrs)", cap("ifconfig | grep -E '^[^ ]|inet|ether '")),
        ("ss", "sockets (ss)", cap("ss -tulpn")),
        ("netstat", "netstat", cap("netstat -tulpn")),
        ("arp", "arp table", cap("ip -br neigh")),
        ("ping", "ping (x4)", cap("ping -c 4 1.1.1.1")),
        ("mtr", "mtr (report)", cap("mtr -r -c 3 1.1.1.1")),
        ("traceroute", "traceroute", cap("traceroute -q1 -w2 1.1.1.1")),
        ("nethogs", "nethogs (live)", term("sudo nethogs")),
        ("iftop", "iftop (live)", term("sudo iftop")),
        ("iptraf", "iptraf-ng (live)", term("sudo iptraf-ng")),
        ("ncat", "ncat (listen)", term("ncat -lvnp 4444")),
    ]),
    ("web", "Web", "🕸", [
        ("nikto", "nikto (ref)", cap("nikto -Help 2>&1 | head -n 30")),
        ("sqlmap", "sqlmap (wizard)", term("sqlmap --wizard")),
        ("gobuster", "gobuster (ref)", cap("gobuster --help 2>&1 | head -n 30")),
        ("dirb", "dirb (ref)", cap("dirb 2>&1 | head -n 30")),
        ("ffuf", "ffuf (ref)", cap("ffuf -h 2>&1 | head -n 30")),
        ("wfuzz", "wfuzz (ref)", cap("wfuzz --help 2>&1 | head -n 30")),
        ("whatweb", "whatweb (ref)", cap("whatweb --help 2>&1 | head -n 30")),
        ("wpscan", "wpscan (ref)", cap("wpscan --help 2>&1 | head -n 30")),
        ("commix", "commix (wizard)", term("commix --wizard")),
        ("wapiti", "wapiti (ref)", cap("wapiti -h 2>&1 | head -n 30")),
    ]),
    ("passwords", "Passwords", "🔑", [
        ("hydra", "hydra (ref)", cap("hydra -h 2>&1 | head -n 30")),
        ("john", "john (ref)", cap("john --help 2>&1 | head -n 30")),
        ("hashcat", "hashcat (ref)", cap("hashcat --help 2>&1 | head -n 30")),
        ("medusa", "medusa (ref)", cap("medusa -h 2>&1 | head -n 30")),
        ("crunch", "crunch (ref)", cap("crunch 2>&1 | head -n 25")),
        ("cewl", "cewl (ref)", cap("cewl --help 2>&1 | head -n 25")),
        ("hashid", "hashid (ref)", cap("hashid --help 2>&1 | head -n 20")),
        ("hashidentifier", "hash-identifier", term("hash-identifier")),
    ]),
    ("wifi", "Wi-Fi / Wireless", "📶", [
        ("nmtui", "nmtui (connect)", term("sudo nmtui")),
        ("wavemon", "wavemon (signal)", term("wavemon")),
        ("airmon", "airmon-ng (status)", cap("sudo airmon-ng")),
        ("airodump", "airodump-ng (ref)", cap("airodump-ng --help 2>&1 | head -n 25")),
        ("aircrack", "aircrack-ng (ref)", cap("aircrack-ng --help 2>&1 | head -n 25")),
        ("wifite", "wifite", term("sudo wifite")),
        ("kismet", "kismet", term("sudo kismet")),
        ("reaver", "reaver (ref)", cap("reaver -h 2>&1 | head -n 25")),
        ("bully", "bully (ref)", cap("bully 2>&1 | head -n 25")),
        ("mdk4", "mdk4 (ref)", cap("mdk4 --help 2>&1 | head -n 25")),
    ]),
    ("sniff", "Sniff / Spoof", "📡", [
        ("tcpdump", "tcpdump (20 pkts)", cap("sudo tcpdump -i any -n -c 20 2>&1")),
        ("tshark", "tshark (20 pkts)", cap("sudo tshark -c 20 2>&1")),
        ("ettercap", "ettercap (curses)", term("sudo ettercap -C")),
        ("bettercap", "bettercap", term("sudo bettercap")),
        ("responder", "responder (ref)", cap("responder -h 2>&1 | head -n 25")),
        ("arpspoof", "arpspoof (ref)", cap("arpspoof 2>&1 | head -n 20")),
        ("mitmproxy", "mitmproxy", term("mitmproxy")),
        ("netsniff", "netsniff-ng (ref)", cap("netsniff-ng --help 2>&1 | head -n 25")),
    ]),
    ("pentest", "Exploitation", "💥", [
        ("msf", "metasploit", term("msfconsole")),
        ("msfvenom", "msfvenom (ref)", cap("msfvenom --help 2>&1 | head -n 30")),
        ("searchsploit", "searchsploit (ref)", cap("searchsploit -h 2>&1 | head -n 30")),
        ("setoolkit", "SET (toolkit)", term("sudo setoolkit")),
        ("beef", "BeEF (XSS)", term("beef-xss")),
    ]),
    ("forensics", "Forensics", "🔬", [
        ("binwalk", "binwalk (ref)", cap("binwalk --help 2>&1 | head -n 25")),
        ("foremost", "foremost (ref)", cap("foremost -h 2>&1 | head -n 25")),
        ("exiftool", "exiftool (ref)", cap("exiftool 2>&1 | head -n 25")),
        ("steghide", "steghide (ref)", cap("steghide --help 2>&1 | head -n 25")),
        ("scalpel", "scalpel (ref)", cap("scalpel -h 2>&1 | head -n 25")),
        ("testdisk", "testdisk", term("sudo testdisk")),
        ("ddrescue", "ddrescue (ref)", cap("ddrescue --help 2>&1 | head -n 25")),
    ]),
    ("reversing", "Reversing", "🧩", [
        ("radare2", "radare2 (ref)", cap("r2 -h 2>&1 | head -n 25")),
        ("gdb", "gdb (ref)", cap("gdb --help 2>&1 | head -n 25")),
        ("ltrace", "ltrace (ref)", cap("ltrace --help 2>&1 | head -n 25")),
        ("strace", "strace (ref)", cap("strace -h 2>&1 | head -n 25")),
        ("objdump", "objdump (ref)", cap("objdump --help 2>&1 | head -n 25")),
        ("ropper", "ropper (ref)", cap("ropper --help 2>&1 | head -n 25")),
    ]),
    ("bt", "Bluetooth", "🔵", [
        ("btctl", "bluetoothctl", term("bluetoothctl")),
        ("btmon", "btmon (live)", term("sudo btmon")),
        ("hciconfig", "hciconfig", cap("hciconfig -a")),
        ("hcitool", "hcitool scan", cap("sudo hcitool scan")),
        ("l2ping", "l2ping (ref)", cap("l2ping 2>&1 | head -n 15")),
        ("sdptool", "sdptool browse", cap("sdptool browse 2>&1 | head -n 30")),
    ]),
    ("radio", "Radio / SDR", "📡", [
        ("rtl433", "rtl_433 (live)", term("rtl_433")),
        ("rtlpower", "rtl_power (1 scan)", cap("rtl_power -f 433M:435M:1k -i 1 -1 /dev/stdout")),
        ("rtltest", "rtl_test (live)", term("rtl_test")),
        ("hackrf", "hackrf_info", cap("hackrf_info 2>&1")),
        ("dump1090", "dump1090 (ADS-B)", term("dump1090-fa --interactive")),
    ]),
    ("system", "System", "🖥", [
        ("htop", "htop", term("htop")),
        ("btop", "btop", term("btop")),
        ("iotop", "iotop", term("sudo iotop")),
        ("lsof", "lsof (net)", cap("sudo lsof -i -n -P 2>/dev/null | head -n 40")),
        ("dmesg", "dmesg (err/warn)", cap("dmesg --level=err,warn 2>&1 | tail -n 40")),
        ("journal", "journal (last 40)", cap("journalctl -n 40 --no-pager")),
        ("disks", "disk usage", cap("df -h -x tmpfs -x devtmpfs; echo; lsblk -o NAME,SIZE,TYPE,MOUNTPOINT")),
        ("sensors", "sensors", cap("sensors")),
    ]),
    ("hw", "Hardware", "🔧", [
        ("picocom", "picocom (ref)", cap("picocom --help 2>&1 | head -n 25")),
        ("minicom", "minicom (serial)", term("minicom")),
        ("screen", "screen (ref)", cap("screen --help 2>&1 | head -n 25")),
        ("esptool", "esptool (chip id)", cap("esptool chip_id 2>&1 | head -n 25")),
        ("esptoolpy", "esptool.py (ref)", cap("esptool.py --help 2>&1 | head -n 25")),
        ("avrdude", "avrdude (ref)", cap("avrdude 2>&1 | head -n 25")),
        ("flashrom", "flashrom (ref)", cap("flashrom --help 2>&1 | head -n 25")),
        ("openocd", "openocd (ref)", cap("openocd --help 2>&1 | head -n 25")),
        ("i2cdetect", "i2cdetect (buses)", cap("sudo i2cdetect -l")),
        ("candump", "candump (CAN)", term("candump any")),
        ("cansniffer", "cansniffer", term("cansniffer any")),
        ("sigrok", "sigrok-cli (scan)", cap("sigrok-cli --scan 2>&1")),
    ]),
    ("files", "Files", "📁", [
        ("ranger", "ranger", term("ranger")),
        ("nnn", "nnn", term("nnn")),
        ("mc", "Midnight Commander", term("mc")),
        ("ncdu", "ncdu (disk usage)", term("ncdu")),
        ("bat", "bat (ref)", cap("bat --help 2>&1 | head -n 25")),
        ("hexyl", "hexyl (ref)", cap("hexyl --help 2>&1 | head -n 25")),
        ("xxd", "xxd (ref)", cap("xxd -h 2>&1 | head -n 20")),
        ("tree", "tree (/ L1)", cap("tree -L 1 /")),
    ]),
    ("gps", "GPS", "🛰", [
        ("cgps", "cgps (client)", term("cgps")),
        ("gpsmon", "gpsmon (monitor)", term("gpsmon")),
        ("gpspipe", "gpspipe (10 raw)", cap("gpspipe -r -n 10 2>&1")),
        ("gpsd", "gpsd (start)", term("sudo gpsd -N -D2 /dev/ttyUSB0")),
    ]),
    ("apps", "Apps & Editors", "📝", [
        ("vim", "vim", term("vim")),
        ("nvim", "neovim", term("nvim")),
        ("nano", "nano", term("nano")),
        ("micro", "micro", term("micro")),
        ("tmux", "tmux", term("tmux")),
        ("fzf", "fzf (fuzzy find)", term("fzf")),
        ("ranger", "ranger (file mgr)", term("ranger")),
        ("ipython", "ipython", term("ipython")),
        ("jq", "jq (ref)", cap("jq --help 2>&1 | head -n 25")),
        ("bat", "bat (ref)", cap("bat --help 2>&1 | head -n 25")),
        ("tldr", "tldr (tar)", cap("tldr tar")),
    ]),
    ("games", "Games", "🎮", [
        ("nethack", "nethack", term("nethack")),
        ("ninvaders", "ninvaders", term("ninvaders")),
        ("bastet", "bastet (tetris)", term("bastet")),
        ("nsnake", "nsnake", term("nsnake")),
        ("g2048", "2048", term("2048")),
        ("moonbuggy", "moon-buggy", term("moon-buggy")),
        ("pacman4console", "pacman4console", term("pacman4console")),
        ("greed", "greed", term("greed")),
        ("curseofwar", "curseofwar", term("curseofwar")),
        ("asciiquarium", "asciiquarium", term("asciiquarium")),
        ("cmatrix", "cmatrix", term("cmatrix")),
        ("sl", "sl (steam loco)", term("sl")),
    ]),
    ("qr", "QR & Encode", "🔳", [
        ("qrencode", "qrencode (text→QR)", cap("qrencode -t ANSIUTF8 CyberDeckOS")),
        ("zbarcam", "zbarcam (scan cam)", term("zbarcam")),
        ("zbarimg", "zbarimg (ref)", cap("zbarimg --help 2>&1 | head -n 20")),
        ("base64", "base64 (ref)", cap("base64 --help 2>&1 | head -n 20")),
        ("xxd", "xxd (ref)", cap("xxd --help 2>&1 | head -n 20")),
    ]),
    ("wordlists", "Wordlists", "📚", [
        ("rockyou", "locate rockyou", cap("locate rockyou.txt 2>&1; ls -lh /usr/share/wordlists 2>&1 | head -n 20")),
        ("wordlists", "wordlists (kali)", cap("wordlists 2>&1 | head -n 25")),
        ("cewl", "cewl (ref)", cap("cewl --help 2>&1 | head -n 20")),
    ]),
]
# fmt: on


def build_explore() -> list[MenuItem]:
    """Turn :data:`TOOLKIT` into the Explore submenu tree."""
    categories: list[MenuItem] = []
    for cat_id, label, icon, tools in TOOLKIT:
        items = [
            MenuItem(id=f"{cat_id}-{slug}", label=tlabel, type="command", exec=ex, terminal=term_)
            for slug, tlabel, (ex, term_) in tools
        ]
        categories.append(MenuItem(id=cat_id, label=label, icon=icon, type="submenu", items=items))
    return categories
