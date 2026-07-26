# Tests — fb HMI line editor: buffer edits, key layers, screen geometry

from __future__ import annotations

import string

import pytest

from src.fb import editline, layout
from src.fb.models import ScreenDef


def _resolve(built: dict) -> ScreenDef:
    """Run a built screen through the same pipeline the runtime uses."""
    return ScreenDef.model_validate(layout.apply(built)).resolve()


def _screen(text: str = "nmap", layer: str = editline.DEFAULT_LAYER) -> ScreenDef:
    return _resolve(editline.build_editline("nmap", editline.LineEdit(text), layer))


def _actions(screen: ScreenDef) -> list[str]:
    return [r.touch["action"] for r in screen.regions if r.touch]


# ── the buffer ───────────────────────────────────────────────────────────────


def test_a_new_line_puts_the_cursor_at_the_end() -> None:
    """Prefilled with a command, the user's next keystroke appends to it."""
    line = editline.LineEdit("nmap -sV")
    assert line.cursor == len("nmap -sV")


def test_insert_types_at_the_cursor() -> None:
    line = editline.LineEdit("nmap")
    line.insert(" -sV")
    assert (line.text, line.cursor) == ("nmap -sV", 8)


def test_insert_mid_line_pushes_the_tail_right() -> None:
    line = editline.LineEdit("nmap 10.0.0.1", cursor=4)
    line.insert(" -sV")
    assert line.text == "nmap -sV 10.0.0.1"
    assert line.cursor == 8


def test_backspace_deletes_behind_the_cursor() -> None:
    line = editline.LineEdit("nmap")
    line.backspace()
    assert (line.text, line.cursor) == ("nma", 3)


def test_backspace_at_the_start_is_a_no_op() -> None:
    line = editline.LineEdit("nmap", cursor=0)
    line.backspace()
    assert (line.text, line.cursor) == ("nmap", 0)


def test_delete_removes_under_the_cursor_and_stops_at_the_end() -> None:
    line = editline.LineEdit("nmap", cursor=0)
    line.delete()
    assert line.text == "map"
    line.end()
    line.delete()  # nothing under the cursor
    assert line.text == "map"


def test_the_cursor_clamps_to_the_line() -> None:
    line = editline.LineEdit("ab")
    line.move(+5)
    assert line.cursor == 2
    line.move(-9)
    assert line.cursor == 0


def test_home_and_end() -> None:
    line = editline.LineEdit("nmap -sV")
    line.home()
    assert line.cursor == 0
    line.end()
    assert line.cursor == 8


def test_an_empty_line_survives_every_edit() -> None:
    line = editline.LineEdit("")
    line.backspace()
    line.delete()
    line.move(-1)
    line.end()
    assert (line.text, line.cursor) == ("", 0)


# ── the visible window ───────────────────────────────────────────────────────


def test_a_short_line_is_shown_whole() -> None:
    text, col = editline.LineEdit("nmap").window(20)
    assert (text, col) == ("nmap", 4)


def test_a_long_line_scrolls_to_keep_the_caret_in_view() -> None:
    """Commands outgrow the panel; the tail is where the arguments are."""
    line = editline.LineEdit("a" * 60 + "TAIL")
    text, col = line.window(10)
    assert text == "a" * 5 + "TAIL"  # 9 chars + the caret's own column
    assert col == 9


def test_the_window_follows_the_caret_backwards() -> None:
    line = editline.LineEdit("abcdefghij", cursor=2)
    text, col = line.window(4)
    assert (text, col) == ("abcd", 2)


def test_a_zero_width_window_is_empty_not_a_crash() -> None:
    assert editline.LineEdit("nmap").window(0) == ("", 0)


def test_the_caret_x_tracks_the_column() -> None:
    at_start = editline.field_view(editline.LineEdit("nmap", cursor=0))[1]
    at_three = editline.field_view(editline.LineEdit("nmap", cursor=3))[1]
    assert at_start == editline.TEXT_X
    assert at_three == editline.TEXT_X + 3 * editline.CELL_W


# ── key layers ───────────────────────────────────────────────────────────────


def test_layers_cover_printable_ascii() -> None:
    """A deck that can't type `|` can't pipe. Space is on the control row."""
    typed = {ch for rows in editline.LAYERS.values() for row in rows for ch in row}
    missing = set(string.printable.strip()) - typed
    assert not missing, f"no key for {sorted(missing)}"


def test_no_layer_row_is_wider_than_the_panel() -> None:
    for name, rows in editline.LAYERS.items():
        for row in rows:
            assert len(row) <= editline.KEY_COLS, f"{name} row {row!r} overflows"


def test_every_character_key_types_itself() -> None:
    actions = set(_actions(_screen()))
    for ch in editline.LAYERS[editline.DEFAULT_LAYER][1]:  # the qwerty row
        assert f"ed:ch:{ch}" in actions


def test_the_colon_key_survives_the_action_encoding() -> None:
    """`ed:ch::` has to round-trip — the action vocabulary is colon-separated."""
    actions = _actions(_screen(layer=editline.SHIFT_LAYER))
    action = next(a for a in actions if a.endswith("::"))
    assert action == "ed:ch::"
    # …parsed exactly the way Runtime.dispatch and _handle_edit parse it
    kind, _, arg = action.split(":", 1)[1].partition(":")
    assert (kind, arg) == ("ch", ":")


def test_the_control_row_is_on_every_layer() -> None:
    for layer in editline.LAYERS:
        actions = _actions(_screen(layer=layer))
        for action in ("ed:sp", "ed:bs", "ed:left", "ed:right", "ed:run"):
            assert action in actions, f"{layer} is missing {action}"


def test_the_live_layers_own_key_leads_back_to_letters() -> None:
    """Otherwise a layer with no visible way out strands the user."""
    labels = {r.id: r.text["value"] for r in _screen(layer=editline.SYM_LAYER).regions if r.text}
    assert labels["c-sym-label"] == editline.DEFAULT_LAYER
    labels = {r.id: r.text["value"] for r in _screen(layer=editline.SHIFT_LAYER).regions if r.text}
    assert labels["c-shift-label"] == editline.DEFAULT_LAYER


def test_the_control_row_holds_still_across_layers() -> None:
    """The symbol layer is a row shorter; space must not slide up under a thumb."""

    def control_y(layer: str) -> int:
        region = next(r for r in _screen(layer=layer).regions if r.id == "c-space")
        return region.rect[1]

    assert control_y(editline.SYM_LAYER) == control_y(editline.DEFAULT_LAYER)


def test_an_unknown_layer_falls_back_to_letters() -> None:
    """A stale action must degrade to a usable keyboard, not an empty screen."""
    assert "ed:ch:q" in _actions(_screen(layer="klingon"))


# ── screen geometry ──────────────────────────────────────────────────────────


def test_the_screen_builds_and_resolves() -> None:
    screen = _screen()
    assert screen.id == editline.SCREEN_ID
    assert all(r.rect is not None for r in screen.regions)
    assert any(r.id == "btn-back" for r in screen.regions)  # cancel
    assert any(r.id == editline.RUN_ID for r in screen.regions)


@pytest.mark.parametrize("layer", ["abc", "ABC", "sym"])
def test_nothing_spills_off_the_panel_or_under_the_bottom_bar(layer: str) -> None:
    body = [r for r in _screen(layer=layer).regions if r.z < layout.Z_BOTTOMBAR]
    assert body
    for region in body:
        x, y, w, h = region.rect
        assert x >= 0 and x + w <= layout.PANEL_W, f"{region.id} off the panel"
        assert y + h <= layout.BOTTOMBAR_Y, f"{region.id} under the bottom bar"


def test_keys_do_not_overlap_each_other() -> None:
    keys = [r for r in _screen().regions if r.touch and r.touch["action"].startswith("ed:")]
    boxes = [(r.rect[0], r.rect[1], r.rect[0] + r.rect[2], r.rect[1] + r.rect[3]) for r in keys]
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            overlap = min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])
            assert not overlap, f"{a} overlaps {b}"


def test_the_field_band_is_full_width() -> None:
    """It repaints on every keystroke, and only a full-width blit is safe on fbtft."""
    field = next(r for r in _screen().regions if r.id == editline.FIELD_ID)
    assert field.rect[0] == 0 and field.rect[2] == layout.PANEL_W


def test_the_caret_and_text_sit_inside_the_field_band() -> None:
    """Every text row is repainted as its own band, so none may escape the field."""
    screen = _screen()
    field = next(r for r in screen.regions if r.id == editline.FIELD_ID)
    top, bottom = field.rect[1], field.rect[1] + field.rect[3]
    rows = [editline.row_id(i) for i in range(editline.field_metrics(keys=True).rows)]
    for rid in (editline.CARET_ID, *rows):
        region = next(r for r in screen.regions if r.id == rid)
        assert region.rect[1] >= top, f"{rid} above the field"
        assert region.rect[1] + region.rect[3] <= bottom, f"{rid} below the field"


def test_the_field_shows_the_line_in_a_monospace_font() -> None:
    """The caret is placed by column, which only works on a fixed-width grid."""
    text = next(r for r in _screen("nmap -sV").regions if r.id == editline.row_id(0))
    assert text.text["value"] == "nmap -sV"
    assert text.text["mono"] is True


def test_region_ids_are_unique() -> None:
    for layer in editline.LAYERS:
        _screen(layer=layer)  # ScreenDef validation raises on a duplicate id
