# Tests — fb HMI screen models, colour resolution, YAML loader

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.fb.colors import DEFAULT_COLORS, ColorStore, resolve_color
from src.fb.loader import load_screen
from src.fb.models import RegionDef, ScreenDef


def region(**kw) -> dict:
    base = {"id": "r1", "rect": [0, 0, 10, 10]}
    base.update(kw)
    return base


def screen(*regions: dict, **kw) -> ScreenDef:
    data = {"id": "s", "regions": list(regions)}
    data.update(kw)
    return ScreenDef.model_validate(data)


# --- RegionDef validation -------------------------------------------------


def test_rect_region_valid() -> None:
    r = RegionDef.model_validate(region(z=5, fill="accent", touch={"action": "screen:x"}))
    assert r.rect == [0, 0, 10, 10] and r.z == 5


@pytest.mark.parametrize(
    "bad",
    [
        {"rect": None, "anchor": None},  # neither
        {"rect": [0, 0, 10, 10], "anchor": {"below": 0, "w": 1, "h": 1}},  # both
        {"rect": [0, 0, 10]},  # wrong length
        {"rect": [0, 0, 0, 10]},  # zero width
        {"rect": [0, 0, 10, -1]},  # negative height
        {"rect": None, "anchor": {"w": 10, "h": 10, "sideways": 3}},  # unknown key
        {"rect": None, "anchor": {"w": 10}},  # missing h
        {"rect": None, "anchor": {"w": 0, "h": 10}},  # nonpositive w
        {"rect": None, "anchor": {"left": 0, "right": 5, "w": 1, "h": 1}},  # both h keys
        {"rect": None, "anchor": {"above": 0, "below": 5, "w": 1, "h": 1}},  # both v keys
        {"fill": "accent", "image": "a.png"},  # fill XOR image
        {"touch": {}},  # touch without action
    ],
)
def test_region_validation_errors(bad: dict) -> None:
    with pytest.raises(ValueError):
        RegionDef.model_validate(region(**bad))


def test_region_neither_fill_nor_image_is_transparent() -> None:
    r = RegionDef.model_validate(region())
    assert r.fill is None and r.image is None


def test_text_combines_with_fill_and_defaults_apply() -> None:
    r = RegionDef.model_validate(region(fill="accent", text={"value": "HI"}))
    assert r.text == {"value": "HI"}  # defaults live in the compositor


def test_text_stands_alone_on_transparent() -> None:
    r = RegionDef.model_validate(
        region(
            text={"value": "HI", "color": "#ff0000", "size": 20, "align": "center", "valign": "top"}
        )
    )
    assert r.fill is None and r.image is None and r.text is not None


@pytest.mark.parametrize(
    "bad",
    [
        {"image": "a.png", "text": {"value": "HI"}},  # text never combines with image
        {"text": {}},  # missing value
        {"text": {"value": 3}},  # non-string value
        {"text": {"value": "HI", "size": 0}},  # nonpositive size
        {"text": {"value": "HI", "size": True}},  # bool is not a size
        {"text": {"value": "HI", "size": "big"}},  # non-int size
        {"text": {"value": "HI", "color": 7}},  # non-string color
        {"text": {"value": "HI", "align": "middle"}},  # bad align
        {"text": {"value": "HI", "valign": "center"}},  # bad valign
        {"text": {"value": "HI", "font": "comic"}},  # unknown key
    ],
)
def test_text_validation_errors(bad: dict) -> None:
    with pytest.raises(ValueError):
        RegionDef.model_validate(region(**bad))


def test_duplicate_region_ids_rejected() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        screen(region(), region())


# --- anchor resolution ----------------------------------------------------


def test_doc_example_below_sibling_left_edge() -> None:
    s = screen(
        region(id="statusbar", rect=[0, 0, 320, 20]),
        region(
            id="content", rect=None, anchor={"below": "statusbar", "left": 0, "w": 320, "h": 200}
        ),
        size=[320, 240],
    ).resolve()
    assert s.regions[1].rect == [0, 20, 320, 200]


def test_int_edges_pin_far_edges() -> None:
    s = screen(
        region(id="r1", rect=None, anchor={"right": 320, "above": 240, "w": 50, "h": 30}),
    ).resolve()
    assert s.regions[0].rect == [270, 210, 50, 30]


def test_sibling_placement_all_sides() -> None:
    s = screen(
        region(id="hub", rect=[100, 100, 40, 20]),
        region(id="n", rect=None, anchor={"above": "hub", "left": 100, "w": 40, "h": 10}),
        region(id="s2", rect=None, anchor={"below": "hub", "left": 100, "w": 40, "h": 10}),
        region(id="e", rect=None, anchor={"right": "hub", "below": 100, "w": 10, "h": 20}),
        region(id="w2", rect=None, anchor={"left": "hub", "below": 100, "w": 10, "h": 20}),
    ).resolve()
    rects = {r.id: r.rect for r in s.regions}
    assert rects["n"] == [100, 90, 40, 10]
    assert rects["s2"] == [100, 120, 40, 10]
    assert rects["e"] == [140, 100, 10, 20]
    assert rects["w2"] == [90, 100, 10, 20]


def test_forward_reference_and_chain() -> None:
    # "a" anchors to "b" which is declared later and itself anchored.
    s = screen(
        region(id="a", rect=None, anchor={"below": "b", "left": 0, "w": 10, "h": 10}),
        region(id="b", rect=None, anchor={"below": "base", "left": 0, "w": 10, "h": 10}),
        region(id="base", rect=[0, 0, 10, 5]),
    ).resolve()
    rects = {r.id: r.rect for r in s.regions}
    assert rects["b"] == [0, 5, 10, 10]
    assert rects["a"] == [0, 15, 10, 10]


def test_unknown_sibling_raises() -> None:
    s = screen(region(id="a", rect=None, anchor={"below": "ghost", "w": 10, "h": 10}))
    with pytest.raises(ValueError, match="unresolvable"):
        s.resolve()


def test_circular_anchors_raise() -> None:
    s = screen(
        region(id="a", rect=None, anchor={"below": "b", "w": 10, "h": 10}),
        region(id="b", rect=None, anchor={"below": "a", "w": 10, "h": 10}),
    )
    with pytest.raises(ValueError, match="unresolvable"):
        s.resolve()


def test_axis_without_key_defaults_to_zero() -> None:
    s = screen(region(id="a", rect=None, anchor={"w": 10, "h": 10})).resolve()
    assert s.regions[0].rect == [0, 0, 10, 10]


# --- colours ----------------------------------------------------------------


def test_resolve_color_hex_and_names() -> None:
    assert resolve_color("#ff8000") == (255, 128, 0)
    assert resolve_color("accent") == (46, 230, 110)  # deck green #2ee66e
    assert resolve_color("black") == (0, 0, 0)


def test_resolve_color_unknown_and_bad_hex_are_black() -> None:
    assert resolve_color("no-such-colour") == (0, 0, 0)
    assert resolve_color("#12345") == (0, 0, 0)
    assert resolve_color("#zzzzzz") == (0, 0, 0)


def test_resolve_color_prefs_override() -> None:
    assert resolve_color("accent", {"accent": "#010203"}) == (1, 2, 3)


def test_color_store_missing_and_corrupt_files_yield_defaults(tmp_path: Path) -> None:
    store = ColorStore(tmp_path / "fb-colors.json")
    assert store.load() == DEFAULT_COLORS
    store.path.write_text("{not json", encoding="utf-8")
    assert store.load() == DEFAULT_COLORS


def test_color_store_roundtrip_merges_over_defaults(tmp_path: Path) -> None:
    store = ColorStore(tmp_path / "fb-colors.json")
    store.save({"accent": "#123456", "junk": 7})  # non-str values ignored on load
    loaded = store.load()
    assert loaded["accent"] == "#123456"
    assert loaded["bg"] == DEFAULT_COLORS["bg"]
    assert "junk" not in loaded
    assert json.loads(store.path.read_text())["accent"] == "#123456"


# --- loader -----------------------------------------------------------------


def test_load_screen_resolves_anchors(tmp_path: Path) -> None:
    f = tmp_path / "s.yaml"
    f.write_text(
        "id: t\n"
        "regions:\n"
        "  - id: bar\n"
        "    rect: [0, 0, 320, 20]\n"
        "  - id: body\n"
        "    anchor: { below: bar, left: 0, w: 320, h: 220 }\n",
        encoding="utf-8",
    )
    s = load_screen(f)
    assert s.size == [320, 240]
    assert s.regions[1].rect == [0, 20, 320, 220]


def test_load_screen_rejects_non_mapping(tmp_path: Path) -> None:
    f = tmp_path / "s.yaml"
    f.write_text("- just\n- a list\n", encoding="utf-8")
    with pytest.raises(ValueError, match="mapping"):
        load_screen(f)


def test_repo_menu_yaml_loads() -> None:
    # Loaded (unexpanded) the home menu is a status bar + a grid over 4 items;
    # tokens resolve to concrete rects, and the item actions drive navigation.
    s = load_screen(Path(__file__).parent.parent / "screens" / "menu.yaml")
    assert s.id == "menu"
    assert all(r.rect is not None for r in s.regions)
    assert any(r.grid is not None for r in s.regions)  # grid region present
    actions = {it.action for it in s.items}
    assert actions >= {"screen:explore", "screen:controls", "screen:settings", "screen:power"}
