# Tests — fb HMI layout module (tokens, derivation, chrome, loader substitution)

from __future__ import annotations

import pytest

from src.fb import layout
from src.fb.models import ScreenDef

# --- derived tokens recompute from the base ---------------------------------


def test_derived_tokens_follow_the_base() -> None:
    assert layout.BODY_Y == layout.STATUSBAR_H + layout.TITLE_H
    assert layout.BOTTOMBAR_Y == layout.PANEL_H - layout.BOTTOMBAR_H
    assert layout.BODY_H == layout.BOTTOMBAR_Y - layout.BODY_Y
    assert layout.BODY_W == layout.PANEL_W - 2 * layout.MARGIN
    assert layout.NEXT_X == layout.PANEL_W - layout.MARGIN - layout.NAV_W
    assert layout.PREV_X == layout.NEXT_X - layout.GAP - layout.NAV_W


def test_token_table_is_ints_only() -> None:
    assert layout.TOKENS["PANEL_W"] == 320
    assert all(isinstance(v, int) for v in layout.TOKENS.values())
    assert all(k.isupper() for k in layout.TOKENS)


# --- token substitution ------------------------------------------------------


def test_resolve_tokens_in_rect_and_grid() -> None:
    data = {
        "id": "s",
        "regions": [
            {
                "id": "g",
                "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"],
                "grid": {
                    "columns": "GRID_COLS",
                    "rows": "GRID_ROWS",
                    "gap": "GAP",
                    "tile_fill": "surface",
                },
            }
        ],
    }
    out = layout.resolve_tokens(data)
    g = out["regions"][0]
    assert g["rect"] == [layout.BODY_X, layout.BODY_Y, layout.BODY_W, layout.BODY_H]
    assert g["grid"]["columns"] == layout.GRID_COLS
    assert g["grid"]["gap"] == layout.GAP
    assert g["grid"]["tile_fill"] == "surface"  # non-token strings untouched


def test_resolve_tokens_leaves_ints_and_sibling_ids() -> None:
    data = {
        "id": "s",
        "regions": [
            {"id": "a", "rect": [0, 0, 10, 10]},
            {"id": "b", "anchor": {"below": "a", "left": 0, "w": "BODY_W", "h": 20}},
        ],
    }
    out = layout.resolve_tokens(data)
    assert out["regions"][1]["anchor"]["below"] == "a"  # sibling id preserved
    assert out["regions"][1]["anchor"]["w"] == layout.BODY_W  # token resolved


def test_unknown_token_in_rect_is_loud() -> None:
    with pytest.raises(ValueError, match="not a number or a known layout token"):
        layout.resolve_tokens({"id": "s", "regions": [{"id": "r", "rect": [0, 0, "NOPE", 10]}]})


# --- chrome builder ----------------------------------------------------------


def test_chrome_root_is_just_the_bar_fill() -> None:
    # chrome now only lays the bar fill; the runtime injects the live segments.
    regions = layout.chrome("root")
    assert [r["id"] for r in regions] == ["statusbar"]
    assert not any(x in [r["id"] for r in regions] for x in ("title", "bottombar", "btn-back"))


def test_build_statusbar_hides_absent_segments_and_packs() -> None:
    # no battery / empty clipboard+jobs -> only network + clock, no gaps
    lean = layout.build_statusbar(
        {"netstate": "on", "batt": "", "clipcount": "", "jobs": "", "clock": "9:41"}
    )
    ids = [r["id"] for r in lean]
    assert "sb-bat-icon" not in ids and "sb-clip-icon" not in ids and "sb-jobs-icon" not in ids
    assert "sb-net" in ids and "sb-clock" in ids

    full = layout.build_statusbar(
        {"netstate": "on", "batt": "80%", "clipcount": "3", "jobs": "1", "clock": "9:41"}
    )
    fids = {r["id"] for r in full}
    assert {"sb-bat-icon", "sb-clip-icon", "sb-jobs-icon"} <= fids
    net = next(r for r in full if r["id"] == "sb-net")
    assert net["touch"]["action"] == "screen:network" and net["icon"]["frames"] == 3
    clip = next(r for r in full if r["id"] == "sb-clip-icon")
    assert clip["touch"]["action"] == "screen:clipboard"


def test_chrome_standard_appends_title_and_back() -> None:
    regions = layout.chrome("standard", title="NETWORK", accent="accent2")
    ids = [r["id"] for r in regions]
    # chrome tail (after the status strip) is title -> bottombar -> back
    assert ids[-3:] == ["title", "bottombar", "btn-back"]
    title = next(r for r in regions if r["id"] == "title")
    assert title["text"]["value"] == "NETWORK" and title["text"]["color"] == "accent2"
    back = next(r for r in regions if r["id"] == "btn-back")
    assert back["touch"]["action"] == "back"
    assert back["rect"] == [layout.BACK_X, layout.BTN_Y, layout.BACK_W, layout.BTN_H]


def test_chrome_nav_adds_pager() -> None:
    ids = [r["id"] for r in layout.chrome("nav", title="EXPLORE")]
    assert ids[-4:] == ["btn-back", "page-ind", "btn-prev", "btn-next"]


def test_unknown_chrome_kind_raises() -> None:
    with pytest.raises(ValueError, match="unknown chrome kind"):
        layout.chrome("fancy")


# --- apply (chrome + tokens together, as the loader uses it) -----------------


def test_apply_injects_chrome_and_resolves_tokens() -> None:
    data = {
        "id": "explore",
        "background": "bg",
        "chrome": {"kind": "nav", "title": "EXPLORE", "accent": "accent"},
        "regions": [
            {
                "id": "grid",
                "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"],
                "grid": {"columns": 2, "rows": 3},
            }
        ],
    }
    out = layout.apply(data)
    ids = [r["id"] for r in out["regions"]]
    assert ids[0] == "statusbar" and "title" in ids and "btn-back" in ids  # chrome first
    assert ids[-1] == "grid"  # screen's own region kept, after the chrome
    screen = ScreenDef.model_validate(out).resolve()  # validates + resolves clean
    grid = next(r for r in screen.regions if r.id == "grid")
    assert grid.rect == [layout.BODY_X, layout.BODY_Y, layout.BODY_W, layout.BODY_H]


def test_apply_accepts_bare_kind_string() -> None:
    out = layout.apply({"id": "s", "chrome": "root", "regions": []})
    assert [r["id"] for r in out["regions"]] == ["statusbar"]  # segments injected at runtime
