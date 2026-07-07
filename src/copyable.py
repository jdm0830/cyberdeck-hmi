# CyberDeckOS — Copyable Values

"""Tap-to-copy markup helpers for network values.

Under ``fbterm`` there is no OS clipboard, so "copy" is an in-app action: each
value is rendered as a Textual ``[@click=app.copy(...)]`` link that a tap (or a
mouse click in the emulator) dispatches. Three pure helpers:

* :func:`classify` — name a single value's type (``mac`` / ``ipv4`` / ``ipv6`` /
  ``port`` / ``port_range`` / ``hostname``), or ``None`` if it isn't one.
* :func:`span` — wrap one *known* value in a copy link.
* :func:`linkify` — scan free-form text (e.g. captured ``nmap`` output) and wrap
  every value it recognises, leaving the surrounding prose markup-escaped.

Octet/port ranges are validated so version strings (``1.0.0``) and latencies
(``0.0012``) never become links.
"""

from __future__ import annotations

import re

from rich.markup import escape

# A short glyph per kind, used by the clipboard menu/history rows.
KIND_ICON = {
    "mac": "🔗",
    "ipv4": "🌐",
    "ipv6": "🌐",
    "port": "⇢",
    "port_range": "⇢",
    "hostname": "🏷",
    "text": "📋",
}

MAX_PORT = 65535

# ── value patterns ────────────────────────────────────────────────────────────
# Kept as *core* patterns (no anchors) so classify() can fullmatch them and
# linkify() can embed them in a scanner with its own boundaries.
_MAC = r"(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}"
_IPV4 = r"(?:\d{1,3}\.){3}\d{1,3}"
_PORT_RANGE = r"\d{1,5}-\d{1,5}"
_PORT = r"\d{1,5}"
# A dotted host name ending in an alphabetic TLD (so 1.0.0 / 192.168.1.1 don't
# qualify — those are handled by the numeric patterns first).
_HOST = r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}"
# Comprehensive IPv6 (the canonical variant-list regex).
_IPV6 = (
    r"(?:"
    r"(?:[0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4}|"
    r"(?:[0-9A-Fa-f]{1,4}:){1,7}:|"
    r"(?:[0-9A-Fa-f]{1,4}:){1,6}:[0-9A-Fa-f]{1,4}|"
    r"(?:[0-9A-Fa-f]{1,4}:){1,5}(?::[0-9A-Fa-f]{1,4}){1,2}|"
    r"(?:[0-9A-Fa-f]{1,4}:){1,4}(?::[0-9A-Fa-f]{1,4}){1,3}|"
    r"(?:[0-9A-Fa-f]{1,4}:){1,3}(?::[0-9A-Fa-f]{1,4}){1,4}|"
    r"(?:[0-9A-Fa-f]{1,4}:){1,2}(?::[0-9A-Fa-f]{1,4}){1,5}|"
    r"[0-9A-Fa-f]{1,4}:(?::[0-9A-Fa-f]{1,4}){1,6}|"
    r":(?:(?::[0-9A-Fa-f]{1,4}){1,7}|:)"
    r")"
)


def _valid_ipv4(value: str) -> bool:
    parts = value.split(".")
    return len(parts) == 4 and all(p.isdigit() and int(p) <= 255 for p in parts)


def _valid_port(value: str) -> bool:
    return value.isdigit() and 1 <= int(value) <= MAX_PORT


def _valid_port_range(value: str) -> bool:
    lo, _, hi = value.partition("-")
    return _valid_port(lo) and _valid_port(hi)


# Fullmatch matchers for classify(), in most-specific-first order.
_CLASSIFY: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("mac", re.compile(_MAC + r"\Z")),
    ("ipv6", re.compile(_IPV6 + r"\Z")),
    ("ipv4", re.compile(_IPV4 + r"\Z")),
    ("port_range", re.compile(_PORT_RANGE + r"\Z")),
    ("port", re.compile(_PORT + r"\Z")),
    ("hostname", re.compile(_HOST + r"\Z")),
)

_VALIDATORS = {
    "ipv4": _valid_ipv4,
    "port": _valid_port,
    "port_range": _valid_port_range,
}


def classify(value: str) -> str | None:
    """Return the copyable kind of *value*, or ``None`` if it isn't one."""
    value = value.strip()
    if not value:
        return None
    for kind, pattern in _CLASSIFY:
        if pattern.match(value):
            check = _VALIDATORS.get(kind)
            if check is None or check(value):
                return kind
    return None


def _action_arg(value: str) -> str:
    """Escape *value* for embedding inside a Textual action-string literal."""
    return value.replace("\\", "\\\\").replace("'", "\\'")


def span(value: str, kind: str | None = None) -> str:
    """Markup for one copyable value: a ``[@click=app.copy(...)]`` link.

    *kind* is auto-detected when omitted. Unknown values are returned escaped but
    unlinked, so callers can wrap anything safely.
    """
    kind = kind or classify(value)
    display = escape(value)
    if kind is None:
        return display
    return f"[@click=app.copy('{_action_arg(value)}','{kind}')]{display}[/]"


# ── free-form scanner ─────────────────────────────────────────────────────────
# One master pass over arbitrary text. Alternatives are tried left-to-right at
# each position, so order = priority. A bare port number is deliberately only
# linked in a "N/tcp" context (via the `port`+`proto` groups); linking every
# stray integer would be noise.
# An address may carry a trailing ``:PORT`` (``ip:port``, ``host:port``,
# ``[ipv6]:port``). We link that port too — but ONLY in this address context, so
# stray ``01:16``-style numbers never get linked. A bare port is otherwise only
# linked in a ``N/tcp`` context.
_SCAN = re.compile(
    r"(?P<mac>(?<![:\w-])" + _MAC + r"(?![:\w-]))"
    r"|\[(?P<ap6>" + _IPV6 + r")\](?::(?P<ap6port>\d{1,5}))?"
    r"|(?P<ip4>(?<![.\w])" + _IPV4 + r")(?::(?P<ip4port>\d{1,5}))?(?![.\w])"
    r"|(?P<ipv6>(?<![:.\w])" + _IPV6 + r"(?![:.\w]))"
    r"|(?P<prange>(?<![-.\w])" + _PORT_RANGE + r"(?![-.\w]))"
    r"|(?P<port>\b" + _PORT + r")/(?P<proto>tcp|udp|sctp)\b"
    r"|(?P<host>(?<![.\w])" + _HOST + r")(?::(?P<hostport>\d{1,5}))?(?![.\w])",
    re.IGNORECASE,
)


def linkify(text: str) -> str:
    """Wrap every recognised value in *text* as a copy link; escape the rest.

    The result is Textual markup (pass ``markup=True`` to the ``Static``). Used
    for captured CLI output (``nmap``, ``ss`` …) so every address / port / host /
    MAC / range it prints becomes tap-to-copy.
    """
    out: list[str] = []
    pos = 0

    def emit_port(port: str | None) -> None:
        """Append a ``:PORT`` that trails an address (port linked on its own)."""
        if port is None:
            return
        out.append(":")
        out.append(span(port, "port") if _valid_port(port) else escape(port))

    for m in _SCAN.finditer(text):
        out.append(escape(text[pos : m.start()]))
        if m.group("mac") is not None:
            out.append(span(m.group("mac"), "mac"))
        elif m.group("ap6") is not None:  # [ipv6]:port
            out.append("\\[")  # literal bracket, not a markup tag
            out.append(span(m.group("ap6"), "ipv6"))
            out.append("]")
            emit_port(m.group("ap6port"))
        elif m.group("ip4") is not None:  # ipv4 with optional :port
            ip = m.group("ip4")
            if _valid_ipv4(ip):
                out.append(span(ip, "ipv4"))
                emit_port(m.group("ip4port"))
            else:
                out.append(escape(m.group(0)))
        elif m.group("ipv6") is not None:
            out.append(span(m.group("ipv6"), "ipv6"))
        elif m.group("prange") is not None:
            pr = m.group("prange")
            out.append(span(pr, "port_range") if _valid_port_range(pr) else escape(pr))
        elif m.group("port") is not None:  # bare port only in N/tcp context
            p = m.group("port")
            out.append(span(p, "port") if _valid_port(p) else escape(p))
            out.append(escape("/" + m.group("proto")))
        elif m.group("host") is not None:  # host with optional :port
            out.append(span(m.group("host"), "hostname"))
            emit_port(m.group("hostport"))
        pos = m.end()
    out.append(escape(text[pos:]))
    return "".join(out)
