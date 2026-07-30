# Tests — fb HMI terminal: PTY session, VT render, chrome frame, runtime wiring

from __future__ import annotations

import time

import pyte
import pytest

from src.fb import layout, terminal
from src.fb.colors import resolve_color
from src.fb.compositor import Compositor
from src.fb.input import Back, Key, Nav, Scroll, Select, TouchTap
from src.fb.runtime import Runtime
from src.fb.terminal import (
    PtySession,
    TerminalController,
    TerminalRenderer,
    _resolve_cell_color,
    cell_size,
    terminal_frame,
)


class FakeFB:
    width = 320
    height = 240

    def __init__(self) -> None:
        self.full_blits = 0
        self.rect_blits: list[tuple[int, int, int, int]] = []

    def blit_full(self, data: bytes) -> None:
        self.full_blits += 1

    def blit_rect(self, x: int, y: int, w: int, h: int, data: bytes) -> None:
        self.rect_blits.append((x, y, w, h))

    def unblank(self) -> None:  # pragma: no cover - loop-only
        pass


class FakeReader:
    def __init__(self, batches: list[list] | None = None) -> None:
        self.batches = list(batches or [])

    def poll(self, timeout: float | None = 0.0) -> list:
        return self.batches.pop(0) if self.batches else []


# ── geometry ─────────────────────────────────────────────────────────────────


def test_cell_grid_matches_panel() -> None:
    cw, ch = cell_size()
    assert cw > 0 and ch > 0
    comp = Compositor(FakeFB())
    tc = TerminalController(comp)
    # The grid fills the band between the status bar and the Back bar.
    assert tc.cols == terminal.GRID_W // cw
    assert tc.rows == terminal.GRID_H // ch
    assert terminal.GRID_Y == layout.STATUSBAR_H
    assert terminal.GRID_H == layout.BOTTOMBAR_Y - layout.STATUSBAR_H


# ── colour mapping ───────────────────────────────────────────────────────────


def test_default_colours_defer_to_theme() -> None:
    assert _resolve_cell_color("default", bold=False, is_fg=True, prefs=None) is None
    assert _resolve_cell_color("default", bold=True, is_fg=False, prefs=None) is None


def test_ansi_and_bright_and_hex() -> None:
    assert _resolve_cell_color("green", bold=False, is_fg=True, prefs=None) == (0, 205, 0)
    # bold intensifies a foreground colour to its bright variant
    assert _resolve_cell_color("green", bold=True, is_fg=True, prefs=None) == (0, 255, 0)
    # background ignores bold (no bright-on-bg)
    assert _resolve_cell_color("green", bold=True, is_fg=False, prefs=None) == (0, 205, 0)
    assert _resolve_cell_color("ff8800", bold=False, is_fg=True, prefs=None) == (255, 136, 0)
    assert _resolve_cell_color("bogus", bold=False, is_fg=True, prefs=None) is None


# ── renderer ─────────────────────────────────────────────────────────────────


def _feed(cols: int, rows: int, data: bytes) -> pyte.Screen:
    screen = pyte.Screen(cols, rows)
    pyte.ByteStream(screen).feed(data)
    return screen


def test_renderer_paints_glyphs_and_colours() -> None:
    comp = Compositor(FakeFB())
    cw, ch = cell_size()
    r = TerminalRenderer(comp.canvas, (0, 0), (cw, ch), cols=20)
    screen = _feed(20, 3, b"hi\x1b[31mR\x1b[0m")
    box = r.paint_row(screen, 0)
    assert box == (0, 0, 20 * cw, ch)
    px = comp.canvas.img.load()
    # a red cell somewhere in the third column band means the glyph was drawn
    red = resolve_color("#cd0000")  # ANSI red == (205,0,0)
    band = [px[x, y] for x in range(2 * cw, 3 * cw) for y in range(ch)]
    assert red in band


def test_renderer_cursor_block_uses_accent() -> None:
    comp = Compositor(FakeFB())
    cw, ch = cell_size()
    r = TerminalRenderer(comp.canvas, (0, 0), (cw, ch), cols=20)
    screen = _feed(20, 3, b"")
    r.paint_row(screen, 0, cursor_col=0)
    px = comp.canvas.img.load()
    accent = resolve_color("accent")
    assert px[0, 0] == accent


# ── chrome frame ─────────────────────────────────────────────────────────────


def test_terminal_frame_has_back_and_title() -> None:
    frame = terminal_frame("nmap -sn 10.0.0.0/24")
    ids = {r.id for r in frame.regions}
    assert {"topbar", "ttitle", "term", "bottombar", "btn-back", "thint"} <= ids
    back = next(r for r in frame.regions if r.id == "btn-back")
    assert back.touch == {"action": "back"}
    assert all(r.rect is not None for r in frame.regions)  # resolved


def test_terminal_frame_truncates_long_title() -> None:
    frame = terminal_frame("x" * 200)
    ttitle = next(r for r in frame.regions if r.id == "ttitle")
    assert ttitle.text["value"].endswith("...") and len(ttitle.text["value"]) <= 50


# ── PTY session ──────────────────────────────────────────────────────────────


def _drain(session: PtySession, timeout: float = 3.0) -> bytes:
    out = b""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        out += session.read()
        if not session.alive():
            out += session.read()  # final drain after EOF/EIO
            break
        time.sleep(0.01)
    return out


def test_pty_session_runs_and_captures_output() -> None:
    session = PtySession(["/bin/sh", "-c", "printf 'ABC123'"], size=(10, 40)).start()
    try:
        out = _drain(session)
        assert b"ABC123" in out
        assert not session.alive()
        assert session.status == 0
    finally:
        session.close()


def test_pty_session_close_kills_child() -> None:
    session = PtySession(["/bin/sh", "-c", "sleep 30"], size=(10, 40)).start()
    assert session.alive()
    session.close()
    assert not session.alive()
    assert session.master == -1


# ── controller end-to-end ────────────────────────────────────────────────────


def test_terminal_blits_are_full_width() -> None:
    # Every terminal blit must be x==0 and full panel width so FrameBuffer.blit_rect
    # takes the single stride-aligned pwrite path — a partial-width blit writes per
    # scanline and floods the fbtft SPI path, which wedges the panel/kernel.
    comp = Compositor(FakeFB())
    tc = TerminalController(comp)
    tc.open("printf 'a\\nb\\nc\\nd\\n'; sleep 0.05", title="blits")
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        tc.pump()
        if tc.exited:
            break
        time.sleep(0.01)
    tc.pump()
    # Grid-area blits (the frequent, per-frame ones) must be full-width so
    # blit_rect uses one stride-aligned pwrite. One-off chrome repaints outside
    # the grid (e.g. the exit hint) are infrequent and fine.
    grid_blits = [b for b in comp.fb.rect_blits if layout.STATUSBAR_H <= b[1] < layout.BOTTOMBAR_Y]
    assert grid_blits, "expected at least one dirty-row grid blit"
    for x, _y, w, _h in grid_blits:
        assert x == 0 and w == layout.PANEL_W, (
            f"non-stride grid blit {(x, w)} risks the fbtft wedge"
        )
    tc.close()


def test_controller_runs_command_to_completion() -> None:
    comp = Compositor(FakeFB())
    tc = TerminalController(comp)
    tc.open("printf 'HELLO WORLD\\n'", title="echo")
    assert comp.fb.full_blits == 1  # frame painted once up front
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        tc.pump()
        if tc.exited:
            break
        time.sleep(0.01)
    tc.pump()
    assert tc.exited
    assert "HELLO WORLD" in tc.screen.display[0]
    hint = next(r for r in tc.frame.regions if r.id == "thint")
    assert "Back" in hint.text["value"]
    tc.close()
    assert tc.session is None


# ── runtime wiring ───────────────────────────────────────────────────────────


def _run_tool(rt: Runtime, action: str) -> None:
    """Launch a tool the way the panel does: ``run:`` opens the line editor
    prefilled with the catalogue command, and its RUN button spawns the PTY."""
    rt.dispatch(action)
    rt.dispatch("ed:run")


@pytest.fixture
def runtime() -> Runtime:
    def command_source(cat_id: str, tool_id: str) -> tuple[str, str] | None:
        if (cat_id, tool_id) == ("net", "sleeper"):
            return "sleep 30", "sleeper"
        return None

    rt = Runtime(FakeFB(), FakeReader(), command_source=command_source)
    # a minimal current screen so back-out has something to repaint
    rt._show_built(
        {
            "id": "host",
            "background": "bg",
            "chrome": {"kind": "standard", "title": "HOST"},
            "regions": [
                {
                    "id": "content",
                    "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"],
                    "fill": "surface",
                }
            ],
        }
    )
    return rt


def test_run_action_opens_terminal(runtime: Runtime) -> None:
    _run_tool(runtime, "run:net:sleeper")
    try:
        assert runtime.terminal is not None
        assert runtime.terminal.frame is not None and runtime.terminal.frame.id == "terminal"
    finally:
        if runtime.terminal is not None:
            runtime.terminal.close()


def test_unknown_run_action_is_ignored(runtime: Runtime) -> None:
    _run_tool(runtime, "run:net:nope")
    assert runtime.terminal is None


def test_back_tap_closes_terminal_and_restores_screen(runtime: Runtime) -> None:
    _run_tool(runtime, "run:net:sleeper")
    assert runtime.terminal is not None
    blits_before = runtime.fb.full_blits
    # tap the Back button in the bottom bar
    runtime.handle(TouchTap(layout.BACK_X + 2, layout.BTN_Y + 2))
    assert runtime.terminal is None
    assert runtime.screen is not None and runtime.screen.id == "host"
    assert runtime.fb.full_blits > blits_before  # host screen repainted


def test_esc_closes_terminal(runtime: Runtime) -> None:
    _run_tool(runtime, "run:net:sleeper")
    assert runtime.terminal is not None
    runtime.handle(Back())
    assert runtime.terminal is None
    assert runtime.screen.id == "host"


# --- scrollback (B2) ----------------------------------------------------------


def _fill_history(tc: TerminalController, lines: int = 40) -> None:
    """Push *lines* numbered rows through the emulator without a real PTY."""
    for i in range(1, lines + 1):
        tc.stream.feed(f"L{i}\r\n".encode())


def _open_offline(tc: TerminalController, cols: int = 20, rows: int = 6) -> None:
    """Build just enough controller state to exercise scrolling, no child."""
    tc.cols, tc.rows = cols, rows
    tc.open("true", title="scroll")
    tc.session.close()
    tc.session = None


def test_scrollback_walks_history_and_returns_live() -> None:
    tc = TerminalController(Compositor(FakeFB()))
    _open_offline(tc)
    _fill_history(tc)
    assert not tc.scrolled, "fresh output should leave the view at the live tail"
    live_top = tc.screen.display[0]

    assert tc.scroll(-1) is True
    assert tc.scrolled and tc.scroll_offset == 1
    assert tc.screen.display[0] != live_top  # the view actually moved

    assert tc.scroll(-3) is True
    assert tc.scroll_offset == 4

    assert tc.to_live() is True
    assert not tc.scrolled and tc.scroll_offset == 0
    assert tc.screen.display[0] == live_top
    tc.close()


def test_scroll_reports_false_at_either_end() -> None:
    """A blocked nudge must not claim it moved — the runtime repaints on True."""
    tc = TerminalController(Compositor(FakeFB()))
    _open_offline(tc)
    _fill_history(tc)
    assert tc.scroll(1) is False  # already live, cannot go newer
    assert tc.to_live() is False  # already live, nothing to do
    for _ in range(500):  # walk to the very top
        if not tc.scroll(-1):
            break
    else:
        pytest.fail("never reached the top of history")
    assert tc.scroll(-1) is False  # pinned at the oldest line
    tc.close()


def test_new_output_snaps_back_to_live_and_clears_indicator() -> None:
    """pyte snaps the view to the tail on new output; the hint must follow."""
    tc = TerminalController(Compositor(FakeFB()))
    _open_offline(tc)
    _fill_history(tc)
    tc.scroll(-5)
    assert tc.scrolled
    hint = next(r for r in tc.frame.regions if r.id == "thint")
    assert "▲" in hint.text["value"]

    tc.stream.feed(b"AFTER\r\n")
    assert not tc.scrolled
    tc._set_hint(tc._scroll_hint())
    assert "▲" not in hint.text["value"]
    tc.close()


def test_no_cursor_is_painted_while_scrolled() -> None:
    """The cursor's coords belong to the live tail, so it must not sit on history."""
    tc = TerminalController(Compositor(FakeFB()))
    _open_offline(tc)
    _fill_history(tc)
    painted: list[int | None] = []
    tc.renderer.paint_row = lambda screen, y, cursor_col=None: (  # type: ignore[method-assign]
        painted.append(cursor_col),
        terminal.TerminalRenderer.row_box(tc.renderer, y),
    )[1]
    tc.scroll(-3)
    assert painted and all(c is None for c in painted)
    tc.close()


def test_scroll_page_moves_about_a_screen() -> None:
    tc = TerminalController(Compositor(FakeFB()))
    _open_offline(tc, rows=6)
    _fill_history(tc)
    assert tc.scroll_page(-1) is True
    assert tc.scroll_offset == 5  # rows - 1, so one line of context carries over
    tc.close()


def _terminal_with_history(rt: Runtime, lines: int = 40) -> None:
    _run_tool(rt, "run:net:sleeper")
    assert rt.terminal is not None
    for i in range(1, lines + 1):
        rt.terminal.stream.feed(f"L{i}\r\n".encode())


def test_runtime_nav_and_encoder_scroll_the_terminal(runtime: Runtime) -> None:
    """Nav/Scroll were accepted but did nothing before B2 — the inert surface."""
    _terminal_with_history(runtime)
    term = runtime.terminal
    runtime.handle(Nav("up"))
    assert term.scroll_offset == 1
    runtime.handle(Scroll(2))  # encoder back in time
    assert term.scroll_offset == 3
    runtime.handle(Nav("down"))
    assert term.scroll_offset == 2
    runtime.handle(Select())  # jump to live
    assert term.scroll_offset == 0
    term.close()


def test_runtime_left_right_page_the_terminal(runtime: Runtime) -> None:
    _terminal_with_history(runtime)
    term = runtime.terminal
    runtime.handle(Nav("left"))
    assert term.scroll_offset == term.rows - 1
    runtime.handle(Nav("right"))
    assert term.scroll_offset == 0
    term.close()


def test_bare_pageup_goes_to_the_child_shift_pageup_scrolls(runtime: Runtime) -> None:
    """less/vim need bare PageUp; Shift+PageUp is the scrollback convention."""
    _terminal_with_history(runtime)
    term = runtime.terminal
    sent: list[bytes] = []
    term.send = sent.append  # type: ignore[method-assign]

    runtime.handle(Key("pageup", ""))
    assert term.scroll_offset == 0, "bare PageUp must not scroll the HMI"
    assert sent == [b"\x1b[5~"], "bare PageUp must reach the child"

    runtime.handle(Key("pageup", "", shift=True))
    assert term.scroll_offset == term.rows - 1
    assert len(sent) == 1, "Shift+PageUp is claimed by the HMI"
    term.close()


# --- per-tool install flow (feature parity with the Textual ·get badge) --------


def test_missing_tool_offers_install_not_run() -> None:
    """A missing tool cannot be run — the button must install, not fail in a PTY."""
    from src.fb.catalog import tool_screen

    scr = tool_screen("net", "net-ncat")
    btn = next(r for r in scr["regions"] if r["id"] == "btn-run")
    action = btn["touch"]["action"]
    label = btn["text"]["value"]
    if "INSTALL" in label:
        assert action.startswith("get:"), "install button must fire get:"
    else:
        assert action.startswith("run:"), "installed tool still edits+runs"


def test_manual_tool_is_not_offered_for_install(monkeypatch) -> None:
    """A tool with no install path must state why, never offer a one-tap install.

    No shipped tool is manual any more — the ones that were left the toolkit
    when the Kali repo went. The MECHANISM still has to work, because a custom
    cyberdeck.yaml can name anything, so mark a real tool manual and check the
    panel reacts.
    """
    import src.fb.catalog as fb_catalog
    import src.services.tool_catalog as tc
    from src.fb.catalog import tool_screen

    monkeypatch.setitem(tc.MANUAL_INSTALL, "nmap", "test-only reason")
    # "Installed ✓" deliberately outranks the manual reason, and nmap is present
    # on a dev box — so force the not-installed path to reach the branch.
    monkeypatch.setattr(fb_catalog, "_tool_present", lambda _exec: False)
    scr = tool_screen("recon", "recon-nmap")
    btn = next(r for r in scr["regions"] if r["id"] == "btn-run")
    status = next(r for r in scr["regions"] if r["id"] == "status")
    assert not btn["touch"]["action"].startswith("get:")
    assert status["text"]["value"] == "test-only reason"


def test_category_grid_badges_missing_tools() -> None:
    from src.fb.catalog import category_screen

    scr = category_screen("net")
    labels = [i["label"] for i in scr["items"]]
    # Whatever is missing on this host is badged; nothing installed is.
    from src.fb.catalog import _find_tool
    from src.utils.paths import is_command_available

    for item, label in zip(scr["items"], labels, strict=True):
        tool = _find_tool("net", item["id"])
        present = is_command_available(getattr(tool, "exec", "") or "")
        assert ("·get" in label) is (not present), f"{label} badge disagrees with PATH"


def test_get_action_confirms_then_runs_installer_in_terminal(runtime: Runtime) -> None:
    launched: list[tuple[str, str]] = []
    runtime._launch_terminal = lambda cmd, title: launched.append((cmd, title))  # type: ignore[method-assign]

    runtime.dispatch("get:net:sleeper")
    assert runtime.modal is not None, "install must be confirmed, never silent"
    assert not launched, "nothing runs before the user confirms"

    runtime.close_modal(True)
    assert launched, "confirming must run the installer"
    cmd, title = launched[0]
    # The title names the BINARY being fetched, not the catalogue tool id — the
    # fixture's "sleeper" tool runs `sleep`, and that is what gets installed.
    assert "sleep" in title
    assert "apt-get install" in cmd or "pipx install" in cmd or "go install" in cmd
