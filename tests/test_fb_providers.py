# Tests — fb HMI default providers (service-layer adapters for status bindings)

from __future__ import annotations

from src.fb import providers


def test_default_providers_cover_the_statusbar_keys() -> None:
    p = providers.default_providers()
    assert set(p) == {"clock", "net", "netstate", "batt", "clipcount", "jobs", "bt"}
    assert all(isinstance(fn(), str) for fn in p.values())  # none raise


def test_netstate_is_a_known_icon_state() -> None:
    assert providers.default_providers()["netstate"]() in {"on", "off", "eth", "none"}


def test_clock_is_plain_hh_mm_the_icon_is_separate() -> None:
    value = providers.default_providers()["clock"]()
    assert len(value) == 5 and value[2] == ":"  # "HH:MM", no glyph


def test_clipcount_blank_when_empty(monkeypatch) -> None:
    from src.services.clipboard import ClipboardState

    monkeypatch.setattr("src.services.clipboard.ClipboardStore.load", lambda self: ClipboardState())
    assert providers._clipcount() == ""


def test_net_is_icons_not_ssid_or_ip(monkeypatch) -> None:
    monkeypatch.setattr("src.services.netinfo.status_icons", lambda: "⊕ ≋")
    value = providers._net()
    assert value == "⊕ ≋"
    assert "." not in value and "wlan" not in value.lower()  # no IP, no iface name


def test_net_failure_degrades_to_offline_glyph(monkeypatch) -> None:
    def boom() -> str:
        raise OSError("no route")

    monkeypatch.setattr("src.services.netinfo.status_icons", boom)
    assert providers._net() == "✖"


def test_batt_blank_when_unsensed(monkeypatch) -> None:
    monkeypatch.setattr("src.services.power.discover", lambda: None)
    assert providers._batt() == ""
