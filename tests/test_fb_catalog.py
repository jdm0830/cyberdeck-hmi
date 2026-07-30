# Tests — fb HMI dynamic Explore category screens (built from toolkit data)

from __future__ import annotations

from src.fb import catalog, layout
from src.fb.models import ScreenDef
from src.fb.paginate import expand, page_count


def _built(cat_id: str) -> ScreenDef:
    return ScreenDef.model_validate(layout.apply(catalog.category_screen(cat_id))).resolve()


def test_category_ids_match_the_explore_screen() -> None:
    # The static explore.yaml items must line up with the toolkit categories,
    # or a tile would fire cat:<id> for a category that doesn't exist.
    from src.fb.loader import load_screen

    explore = load_screen("screens/explore.yaml")
    tile_ids = {it.id for it in explore.items}
    assert tile_ids == set(catalog.category_ids())


def test_explore_tiles_carry_the_category_icon_and_hue() -> None:
    # explore.yaml is hand-authored but must not drift from the toolkit files:
    # each tile's glyph + hue mirror its category's icon/hue.
    from src.fb.loader import load_screen
    from src.tooldata import load_categories

    explore = load_screen("screens/explore.yaml")
    tiles = {it.id: it for it in explore.items}
    for cat in load_categories():
        tile = tiles[cat.id]
        assert tile.icon == cat.icon, f"{cat.id}: tile icon {tile.icon} != {cat.icon}"
        assert tile.icon_color == cat.hue, f"{cat.id}: tile hue {tile.icon_color} != {cat.hue}"


def test_category_tiles_carry_per_tool_icons() -> None:
    # The biggest visual win: every tool tile draws its own glyph in its own hue.
    from src.tooldata import load_categories

    recon = next(c for c in load_categories() if c.id == "recon")
    page = expand(_built("recon"), 0)
    icon = next(r for r in page.regions if r.id == "tile-recon-nmap-icon")
    nmap = next(t for t in recon.tools if t.id == "nmap")
    assert icon.icon["name"] == nmap.icon
    assert icon.icon["color"] == nmap.icon_color


def test_tool_screen_shows_the_header_icon_and_about() -> None:
    s = _tool("recon", "recon-nmap")
    icon = next(r for r in s.regions if r.id == "tool-icon")
    assert icon.icon["name"] == "radar-sweep"
    about = next(r for r in s.regions if r.id == "about")
    assert about.text["value"].startswith("Ping-sweep")


def test_category_screen_is_a_valid_paginated_screen() -> None:
    s = _built("recon")
    assert s.id == "cat-recon"
    assert any(r.grid is not None for r in s.regions)
    # Derive the count rather than hardcoding it: the toolkit's contents are
    # curated and change, and a magic number here just fails on every edit.
    from src.toolkit import build_explore

    expected = len(next(c for c in build_explore() if c.id == "recon").items)
    assert page_count(s) >= 1 and len(s.items) == expected
    # nav chrome present: bottom-bar back + pager.
    actions = {r.touch["action"] for r in s.regions if r.touch}
    assert {"back", "page:next", "page:prev"} <= actions


def test_category_tiles_show_real_tool_labels() -> None:
    labels = [
        r.text["value"] for r in expand(_built("recon"), 0).regions if r.id.endswith("-label")
    ]
    assert "nmap (LAN sweep)" in labels


def test_category_tiles_fire_tool_actions() -> None:
    s = _built("recon")
    tile = next(r for r in expand(s, 0).regions if r.id == "tile-recon-nmap")
    assert tile.touch["action"] == "tool:recon:recon-nmap"


def _tool(cat_id: str, tool_id: str) -> ScreenDef:
    return ScreenDef.model_validate(layout.apply(catalog.tool_screen(cat_id, tool_id))).resolve()


def test_tool_screen_shows_command_status_and_run() -> None:
    s = _tool("recon", "recon-nmap")
    assert s.id == "tool-recon-nmap"
    title = next(r for r in s.regions if r.id == "title")
    assert title.text["value"] == "nmap (LAN sweep)"
    cmd = next(r for r in s.regions if r.id == "cmd")
    assert cmd.text["value"] == "nmap -sn 192.168.1.0/24"  # bash -c wrapper stripped
    run = next(r for r in s.regions if r.id == "btn-run")
    assert run.touch["action"] == "run:recon:recon-nmap"
    # bottom-bar Back present too.
    assert any(r.touch and r.touch["action"] == "back" for r in s.regions)


def test_clean_command_unwraps_bash_c() -> None:
    assert catalog._clean_command('bash -c "ss -tunlp"') == "ss -tunlp"
    assert catalog._clean_command("htop") == "htop"


def test_unknown_tool_degrades_to_backable_placeholder() -> None:
    s = _tool("recon", "nope")
    assert s.id == "tool-nope"
    assert any(r.touch and r.touch["action"] == "back" for r in s.regions)


def test_unknown_category_degrades_to_backable_placeholder() -> None:
    s = _built("does-not-exist")
    assert s.id == "cat-does-not-exist"
    assert any(r.touch and r.touch["action"] == "back" for r in s.regions)  # still escapable
