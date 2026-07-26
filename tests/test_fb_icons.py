# Tests — fb HMI drawn multi-colour status icons

from __future__ import annotations

import pytest

from src.fb import icons
from src.fb.colors import resolve_color
from src.fb.models import RegionDef


def _colors(img) -> set[tuple[int, int, int]]:
    """Distinct opaque RGB colours present in an RGBA icon."""
    return {px[:3] for px in img.getdata() if px[3] > 0}


def test_render_is_sized_rgba_with_transparency() -> None:
    img = icons.render("wifi", "on", 16)
    assert img.mode == "RGBA" and img.size == (16, 16)
    assert any(px[3] == 0 for px in img.getdata())  # has transparent pixels


def test_icon_is_multi_colour() -> None:
    # the whole point of the panel: more than one tone (bright + dim), not a flat glyph
    assert len(_colors(icons.render("wifi", "on", 20))) >= 2


def test_network_is_orange_rss_when_on_grey_when_off() -> None:
    # the network icon is an orange RSS feed connected, grey when off
    orange = resolve_color("#ee7b2f")
    grey = resolve_color("muted")
    off = _colors(icons.render("wifi", "off", 24))
    on = _colors(icons.render("wifi", "on", 24))
    assert grey in off and orange not in off  # off => grey tile
    assert orange in on  # on => orange tile


def test_unknown_state_falls_back_to_grey() -> None:
    # an unresolved {netstate} binding must degrade to grey, never crash
    grey = resolve_color("muted")
    assert grey in _colors(icons.render("wifi", "{netstate}", 20))


def test_rss_frames_add_broadcast_waves() -> None:
    # more frames -> more white wave pixels (the animation the runtime advances)
    def whites(frame: int) -> int:
        img = icons.render("wifi", "on", 24, frame=frame)
        return sum(1 for px in img.getdata() if px[:3] == (245, 245, 255))

    assert whites(0) < whites(2)  # waves light up as the frame advances


# --- model validation -------------------------------------------------------


def test_icon_region_valid_with_touch() -> None:
    r = RegionDef.model_validate(
        {
            "id": "sb",
            "rect": [0, 0, 20, 20],
            "icon": {"name": "wifi", "state": "on"},
            "touch": {"action": "screen:network"},
        }
    )
    assert r.icon["name"] == "wifi" and r.touch["action"] == "screen:network"


@pytest.mark.parametrize(
    "bad",
    [
        {"icon": {"name": "wifi"}, "fill": "accent"},  # icon + fill
        {"icon": {"name": "wifi"}, "text": {"value": "x"}},  # icon + text
        {"icon": {"state": "on"}},  # missing name
        {"icon": {"name": "wifi", "size": 0}},  # nonpositive size
        {"icon": {"name": "wifi", "bogus": 1}},  # unknown key
    ],
)
def test_icon_validation_errors(bad: dict) -> None:
    with pytest.raises(ValueError):
        RegionDef.model_validate({"id": "r", "rect": [0, 0, 20, 20], **bad})
