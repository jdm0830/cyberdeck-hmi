"""Unit tests for the copyable-value helpers (classify / span / linkify)."""

from __future__ import annotations

import pytest

from src import copyable as c


@pytest.mark.parametrize(
    "value,kind",
    [
        ("aa:bb:cc:dd:ee:ff", "mac"),
        ("AA-BB-CC-DD-EE-FF", "mac"),
        ("192.168.1.10", "ipv4"),
        ("0.0.0.0", "ipv4"),
        ("255.255.255.255", "ipv4"),
        ("256.1.1.1", None),  # octet > 255
        ("1.2.3", None),  # too few octets
        ("fe80::1", "ipv6"),
        ("2001:db8::ff00:42:8329", "ipv6"),
        ("::1", "ipv6"),
        ("22", "port"),
        ("65535", "port"),
        ("70000", None),  # port > 65535
        ("0", None),  # port must be >= 1
        ("20-25", "port_range"),
        ("1-65535", "port_range"),
        ("1-70000", None),  # range end out of bounds
        ("scanme.nmap.org", "hostname"),
        ("example.co.uk", "hostname"),
        ("1.0.0", None),  # version string, not a host (numeric TLD)
        ("0.0012", None),  # latency-like
        ("hello", None),  # bare word
        ("", None),
    ],
)
def test_classify(value, kind):
    assert c.classify(value) == kind


def test_span_links_known_value():
    assert (
        c.span("192.168.1.10", "ipv4") == "[@click=app.copy('192.168.1.10','ipv4')]192.168.1.10[/]"
    )


def test_span_autodetects_kind():
    assert "app.copy('22','port')" in c.span("22")


def test_span_unknown_is_plain_and_escaped():
    assert c.span("hello world") == "hello world"
    assert c.span("a[b]") == "a\\[b]"  # markup escaped, not linked


def test_span_escapes_action_argument():
    # Defensive: a value with a quote/backslash must not break action parsing.
    out = c.span("a'b\\c", "text")
    assert "app.copy('a\\'b\\\\c','text')" in out


def test_linkify_nmap_output():
    text = (
        "Nmap scan report for scanme.nmap.org (45.33.32.156)\n"
        "Host is up (0.0012s latency).\n"
        "MAC Address: AA:BB:CC:DD:EE:FF (Vendor)\n"
        "22/tcp   open  ssh\n"
        "Not shown: ports 1-1000 filtered [x]"
    )
    out = c.linkify(text)
    assert "app.copy('scanme.nmap.org','hostname')" in out
    assert "app.copy('45.33.32.156','ipv4')" in out
    assert "app.copy('AA:BB:CC:DD:EE:FF','mac')" in out
    assert "app.copy('22','port')" in out
    assert "]22[/]/tcp" in out  # only the number links; /tcp stays literal
    assert "app.copy('1-1000','port_range')" in out
    # Prose is untouched and markup metachars are escaped.
    assert "app.copy('0.0012'" not in out
    assert "\\[x]" in out


def test_linkify_plain_text_roundtrips():
    assert c.linkify("just some prose") == "just some prose"


def _has(markup: str, value: str, kind: str) -> bool:
    return f"app.copy('{value}','{kind}')" in markup


def test_linkify_address_port_forms():
    # ss / netstat / nmap print addr:port — the port must be copyable too.
    s = c.linkify("10.201.7.1:40537")
    assert _has(s, "10.201.7.1", "ipv4") and _has(s, "40537", "port")

    s = c.linkify("[fe80::1]:22")
    assert _has(s, "fe80::1", "ipv6") and _has(s, "22", "port")

    s = c.linkify("scanme.nmap.org:443")
    assert _has(s, "scanme.nmap.org", "hostname") and _has(s, "443", "port")


def test_linkify_wildcard_port_left_alone():
    # 0.0.0.0:* — link the address, leave ":*" literal.
    s = c.linkify("0.0.0.0:*")
    assert _has(s, "0.0.0.0", "ipv4")
    assert ":*" in s and "port" not in s


def test_linkify_does_not_link_timestamps():
    assert "app.copy" not in c.linkify("started at 01:16:33 today")
