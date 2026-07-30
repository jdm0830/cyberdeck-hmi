# Tests — fb HMI grid pagination (expand grid + items into per-page tiles)

from __future__ import annotations

import pytest

from src.fb.models import ScreenDef
from src.fb.paginate import capacity, expand, page_count


def grid_screen(
    n_items: int, *, columns: int = 2, rows: int = 3, extra: list | None = None
) -> ScreenDef:
    regions = [
        {"id": "grid", "rect": [0, 20, 320, 180], "grid": {"columns": columns, "rows": rows}},
    ]
    if extra:
        regions.extend(extra)
    items = [{"id": f"i{k}", "label": f"L{k}", "action": f"go:{k}"} for k in range(n_items)]
    return ScreenDef.model_validate({"id": "s", "regions": regions, "items": items}).resolve()


def test_capacity_and_page_count() -> None:
    s = grid_screen(20, columns=2, rows=3)
    assert capacity(s) == 6
    assert page_count(s) == 4  # ceil(20/6)


def test_page_count_is_at_least_one_when_empty() -> None:
    s = grid_screen(0)
    assert page_count(s) == 1


def _tile_ids(screen) -> list[str]:
    """Base tile ids (the touchable fill regions), excluding -icon/-label."""
    return [r.id for r in screen.regions if r.touch is not None and r.id.startswith("tile-")]


def _label(screen, tile_id: str) -> str:
    return next(r for r in screen.regions if r.id == f"{tile_id}-label").text["value"]


def test_expand_replaces_grid_with_page_tiles() -> None:
    s = grid_screen(20)
    page0 = expand(s, 0)
    assert "grid" not in [r.id for r in page0.regions]
    assert _tile_ids(page0) == ["tile-i0", "tile-i1", "tile-i2", "tile-i3", "tile-i4", "tile-i5"]


def test_expand_second_page_shows_next_slice() -> None:
    s = grid_screen(20)
    assert _tile_ids(expand(s, 1)) == [
        "tile-i6",
        "tile-i7",
        "tile-i8",
        "tile-i9",
        "tile-i10",
        "tile-i11",
    ]


def test_last_page_is_partial() -> None:
    s = grid_screen(20)  # 4 pages, last has 20 - 18 = 2 tiles
    assert _tile_ids(expand(s, 3)) == ["tile-i18", "tile-i19"]


def test_expand_clamps_out_of_range_page() -> None:
    s = grid_screen(20)
    assert _tile_ids(expand(s, 99)) == ["tile-i18", "tile-i19"]
    assert _tile_ids(expand(s, -5))[0] == "tile-i0"


def test_tiles_are_touchable_and_carry_the_item_action() -> None:
    s = grid_screen(6)
    page = expand(s, 0)
    tile = next(r for r in page.regions if r.id == "tile-i2")
    assert tile.touch == {"action": "go:2"}  # fill region carries the action
    assert _label(page, "tile-i2") == "L2"  # label on the -label region
    assert tile.rect is not None and tile.rect[2] > 0 and tile.rect[3] > 0


def test_tiles_are_laid_out_in_a_grid() -> None:
    s = grid_screen(6, columns=2, rows=3)
    tiles = {r.id: r.rect for r in expand(s, 0).regions if r.touch is not None}
    # row-major: i0,i1 top row; i2,i3 middle; i4,i5 bottom.
    assert tiles["tile-i0"][1] == tiles["tile-i1"][1]  # same y
    assert tiles["tile-i0"][0] < tiles["tile-i1"][0]  # i1 to the right
    assert tiles["tile-i2"][1] > tiles["tile-i0"][1]  # next row lower
    assert tiles["tile-i0"][0] == tiles["tile-i2"][0]  # same column x


def test_item_icon_becomes_an_icon_region_beside_the_label() -> None:
    s = ScreenDef.model_validate(
        {
            "id": "s",
            "regions": [
                {"id": "grid", "rect": [0, 0, 320, 200], "grid": {"columns": 1, "rows": 2}}
            ],
            "items": [{"id": "wifi", "label": "Wi-Fi", "action": "noop", "icon": "wifi"}],
        }
    ).resolve()
    page = expand(s, 0)
    icon = next(r for r in page.regions if r.id == "tile-wifi-icon")
    label = next(r for r in page.regions if r.id == "tile-wifi-label")
    assert icon.icon["name"] == "wifi"
    assert label.text["align"] == "left"  # label shifts to make room for the icon
    assert icon.rect[0] < label.rect[0]  # icon sits left of the label


def test_icon_color_tints_the_glyph_not_the_label() -> None:
    s = ScreenDef.model_validate(
        {
            "id": "s",
            "regions": [
                {"id": "grid", "rect": [0, 0, 320, 200], "grid": {"columns": 1, "rows": 1}}
            ],
            "items": [
                {
                    "id": "nmap",
                    "label": "nmap",
                    "action": "noop",
                    "icon": "radar-sweep",
                    "icon_color": "#ff6b57",
                    "color": "text",
                }
            ],
        }
    ).resolve()
    page = expand(s, 0)
    icon = next(r for r in page.regions if r.id == "tile-nmap-icon")
    label = next(r for r in page.regions if r.id == "tile-nmap-label")
    assert icon.icon["color"] == "#ff6b57"  # glyph carries its own hue
    assert label.text["color"] == "text"  # label keeps the item colour


def test_bare_color_still_tints_both_icon_and_label() -> None:
    """Back-compat: an item with `color` but no `icon_color` colours both."""
    s = ScreenDef.model_validate(
        {
            "id": "s",
            "regions": [
                {"id": "grid", "rect": [0, 0, 320, 200], "grid": {"columns": 1, "rows": 1}}
            ],
            "items": [{"id": "x", "label": "X", "action": "n", "icon": "wifi", "color": "accent"}],
        }
    ).resolve()
    page = expand(s, 0)
    icon = next(r for r in page.regions if r.id == "tile-x-icon")
    label = next(r for r in page.regions if r.id == "tile-x-label")
    assert icon.icon["color"] == "accent"
    assert label.text["color"] == "accent"


def test_page_placeholders_substituted() -> None:
    extra = [
        {
            "id": "ind",
            "rect": [0, 200, 320, 20],
            "text": {"value": "{page} / {pages}"},
        }
    ]
    s = grid_screen(20, extra=extra)
    assert next(r for r in expand(s, 0).regions if r.id == "ind").text["value"] == "1 / 4"
    assert next(r for r in expand(s, 2).regions if r.id == "ind").text["value"] == "3 / 4"


def test_expand_does_not_mutate_source() -> None:
    s = grid_screen(20)
    expand(s, 1)
    assert any(r.id == "grid" for r in s.regions)  # original grid intact
    assert len(s.items) == 20


def test_item_fill_and_badge_render_on_tile() -> None:
    s = ScreenDef.model_validate(
        {
            "id": "s",
            "regions": [
                {"id": "grid", "rect": [0, 0, 320, 200], "grid": {"columns": 1, "rows": 2}}
            ],
            "items": [
                {"id": "a", "label": "Alpha", "action": "noop", "fill": "accent", "badge": "3"},
            ],
        }
    ).resolve()
    page = expand(s, 0)
    tile = next(r for r in page.regions if r.id == "tile-a")
    assert tile.fill == "accent"
    assert "3" in _label(page, "tile-a")


# --- model-level validation for grid + items --------------------------------


def test_grid_cannot_combine_with_fill() -> None:
    with pytest.raises(ValueError, match="grid cannot combine"):
        ScreenDef.model_validate(
            {
                "id": "s",
                "regions": [
                    {
                        "id": "g",
                        "rect": [0, 0, 10, 10],
                        "fill": "accent",
                        "grid": {"columns": 1, "rows": 1},
                    }
                ],
            }
        )


def test_grid_requires_positive_dims() -> None:
    with pytest.raises(ValueError, match="positive int"):
        ScreenDef.model_validate(
            {
                "id": "s",
                "regions": [{"id": "g", "rect": [0, 0, 10, 10], "grid": {"columns": 0, "rows": 1}}],
            }
        )


def test_at_most_one_grid_per_screen() -> None:
    with pytest.raises(ValueError, match="at most one grid"):
        ScreenDef.model_validate(
            {
                "id": "s",
                "regions": [
                    {"id": "g1", "rect": [0, 0, 10, 10], "grid": {"columns": 1, "rows": 1}},
                    {"id": "g2", "rect": [0, 20, 10, 10], "grid": {"columns": 1, "rows": 1}},
                ],
            }
        )


def test_items_without_grid_rejected() -> None:
    with pytest.raises(ValueError, match="no grid region"):
        ScreenDef.model_validate(
            {
                "id": "s",
                "regions": [{"id": "r", "rect": [0, 0, 10, 10], "fill": "accent"}],
                "items": [{"id": "a", "label": "A", "action": "noop"}],
            }
        )
