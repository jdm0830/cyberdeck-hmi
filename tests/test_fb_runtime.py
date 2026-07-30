# Tests — fb HMI runtime: navigation, focus cycling, dispatch

from __future__ import annotations

from pathlib import Path

import pytest

from src.fb.input import Back, Nav, Select, TouchTap
from src.fb.runtime import Runtime

SCREENS = Path(__file__).parent.parent / "screens"


def _run_tool(rt: Runtime, action: str = "run:recon:nmap") -> None:
    """Launch a tool the way the panel does: ``run:`` opens the line editor
    prefilled with the catalogue command, and its RUN button spawns the PTY."""
    rt.dispatch(action)
    rt.dispatch("ed:run")


class FakeFB:
    width = 320
    height = 240

    def __init__(self) -> None:
        self.full_blits = 0
        self.rect_blits: list[tuple[int, int, int, int]] = []
        self.unblanks = 0

    def blit_full(self, data: bytes) -> None:
        self.full_blits += 1

    def blit_rect(self, x: int, y: int, w: int, h: int, data: bytes) -> None:
        self.rect_blits.append((x, y, w, h))

    def unblank(self) -> None:
        self.unblanks += 1


class FakeReader:
    """Scripted poll(): one batch of events per call, then empty forever."""

    def __init__(self, batches: list[list] | None = None) -> None:
        self.batches = list(batches or [])

    def poll(self, timeout: float | None = 0.0) -> list:
        return self.batches.pop(0) if self.batches else []


@pytest.fixture
def runtime() -> Runtime:
    rt = Runtime(FakeFB(), FakeReader(), screens_dir=SCREENS)
    rt.show(SCREENS / "menu.yaml", push=False)
    return rt


def _action_runtime() -> tuple[Runtime, list, list]:
    """A runtime with capturing power/net execs, parked on the menu."""
    power: list = []
    net: list = []
    rt = Runtime(
        FakeFB(),
        FakeReader(),
        screens_dir=SCREENS,
        power_exec=power.append,
        net_exec=net.append,
    )
    rt.show(SCREENS / "menu.yaml", push=False)
    return rt, power, net


def test_power_confirm_runs_exec() -> None:
    rt, power, _ = _action_runtime()
    rt.dispatch("pow:reboot")
    assert rt.modal is not None  # a confirm dialog opened
    rt.close_modal(True)  # confirm
    assert power == ["reboot"]


def test_power_cancel_does_not_exec() -> None:
    rt, power, _ = _action_runtime()
    rt.dispatch("pow:poweroff")
    rt.close_modal(False)  # cancel
    assert power == []


def test_net_confirm_runs_exec() -> None:
    rt, _, net = _action_runtime()
    rt.dispatch("net:hotspot")
    assert rt.modal is not None
    rt.close_modal(True)
    assert net == ["hotspot"]


def test_bt_connect_reshows_rebuilt_screen() -> None:
    built = {
        "id": "bluetooth",
        "background": "bg",
        "chrome": {"kind": "standard", "title": "BLUETOOTH"},
        "regions": [
            {"id": "c", "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"], "fill": "surface"}
        ],
    }
    seen: list[str] = []

    def bt_action(rest: str) -> dict | None:
        seen.append(rest)
        return built

    rt = Runtime(FakeFB(), FakeReader(), screens_dir=SCREENS, bt_action=bt_action)
    rt.show(SCREENS / "menu.yaml", push=False)
    blits = rt.fb.full_blits
    rt.dispatch("bt:connect:AA:BB:CC:DD:EE:01")
    assert seen == ["connect:AA:BB:CC:DD:EE:01"]
    assert rt.screen is not None and rt.screen.id == "bluetooth"
    assert rt.fb.full_blits > blits  # repainted in place
    assert rt.history == []  # a refresh, not a push


def test_bt_pair_opens_terminal() -> None:
    rt = Runtime(
        FakeFB(),
        FakeReader(),
        screens_dir=SCREENS,
        bt_pair_command=lambda mac: f"echo pairing {mac}",
    )
    rt.show(SCREENS / "menu.yaml", push=False)
    rt.dispatch("bt:pair:AA:BB:CC:DD:EE:02")
    try:
        assert rt.terminal is not None and rt.terminal.frame.id == "terminal"
    finally:
        if rt.terminal is not None:
            rt.terminal.close()


def test_soft_zero_is_back() -> None:
    from src.fb.input import Soft, TouchTap

    rt, _, _ = _action_runtime()
    rt.handle(TouchTap(200, 50))  # into tile-explore
    assert rt.screen.id == "explore"
    rt.handle(Soft(0))  # leftmost context button = Back
    assert rt.screen.id == "menu"


def test_soft_nonzero_dispatches_without_crash() -> None:
    from src.fb.input import Soft

    rt, _, _ = _action_runtime()
    rt.handle(Soft(2))  # unbound context key → soft:2 → on_action (None) → no crash
    assert rt.screen.id == "menu"


def test_show_renders_full_frame(runtime: Runtime) -> None:
    assert runtime.screen is not None and runtime.screen.id == "menu"
    assert runtime.fb.full_blits == 1
    assert [r.id for r in runtime.focusables] == [
        "tile-welcome",
        "tile-explore",
        "tile-controls",
        "tile-netmodes",
        "tile-settings",
        "tile-power",
    ]


def test_tap_navigates_and_esc_returns(runtime: Runtime) -> None:
    runtime.handle(TouchTap(200, 50))  # inside tile-explore (right column, top row)
    assert runtime.screen.id == "explore"
    assert runtime.fb.full_blits == 2
    runtime.handle(Back())
    assert runtime.screen.id == "menu"
    assert runtime.history == []


def test_tap_on_dead_space_does_nothing(runtime: Runtime) -> None:
    runtime.handle(TouchTap(160, 10))  # statusbar: no touch action
    assert runtime.screen.id == "menu" and runtime.fb.full_blits == 1


def test_esc_at_root_is_noop(runtime: Runtime) -> None:
    runtime.handle(Back())
    assert runtime.screen.id == "menu"


def test_focus_directional_nav_and_select(runtime: Runtime) -> None:
    # Menu tiles by (y, x): 0 welcome(TL) 1 explore(TR) 2 controls(ML)
    # 3 netmodes(MR) 4 settings(BL) 5 power(BR).
    runtime.handle(Nav("down"))  # nothing focused → enter at the first tile
    assert runtime.focus == 0  # welcome (top-left)
    runtime.handle(Nav("right"))  # → explore (top-right)
    assert runtime.focus == 1
    runtime.handle(Nav("down"))  # → netmodes (middle-right)
    assert runtime.focus == 3
    runtime.handle(Nav("left"))  # → controls (middle-left)
    assert runtime.focus == 2
    runtime.handle(Select())
    assert runtime.screen.id == "controls"
    assert runtime.focus is None  # focus resets on navigation


def test_directional_nav_does_not_wrap(runtime: Runtime) -> None:
    runtime.handle(Nav("down"))  # focus welcome (top-left)
    runtime.handle(Nav("up"))  # nothing above → no move
    assert runtime.focus == 0


def test_up_from_nothing_enters_at_last(runtime: Runtime) -> None:
    runtime.handle(Nav("up"))
    assert runtime.focus == len(runtime.focusables) - 1


def test_scroll_cycles_linearly_and_wraps(runtime: Runtime) -> None:
    from src.fb.input import Scroll

    runtime.handle(Scroll(-1))  # wheel down = next; from nothing → first
    assert runtime.focus == 0
    runtime.handle(Scroll(1))  # wheel up past the start wraps to the last
    assert runtime.focus == len(runtime.focusables) - 1


def test_focus_repaints_are_rate_limited() -> None:
    # A burst of nav (keyboard autorepeat / held joystick) must coalesce: painting
    # every event floods the SPI panel and wedges the kernel.
    clock = [1000.0]
    rt = Runtime(FakeFB(), FakeReader(), screens_dir=SCREENS, time_fn=lambda: clock[0])
    rt.show(SCREENS / "menu.yaml", push=False)
    base = len(rt.fb.rect_blits)
    rt.handle(Nav("down"))  # first move → repaints
    rt.handle(Nav("down"))  # same instant → deferred by the rate limit
    rt.handle(Nav("down"))  # deferred
    assert len(rt.fb.rect_blits) - base == 1  # burst coalesced to one repaint (new tile only)
    assert rt.focus != rt._shown_focus  # the index ran ahead of the panel
    clock[0] += 0.2  # time passes → the loop flush catches up
    rt._refresh_focus()
    # flush repaints the old + new tile (2 per-tile bands) → 1 + 2 total
    assert len(rt.fb.rect_blits) - base == 3
    assert rt.focus == rt._shown_focus


def test_focus_blits_are_full_width(runtime: Runtime) -> None:
    from src.fb import layout

    runtime.handle(Nav("down"))
    runtime.handle(Nav("down"))  # a move that repaints old + new tiles
    assert runtime.fb.rect_blits, "expected focus-move blits"
    for x, _y, w, _h in runtime.fb.rect_blits:
        assert x == 0 and w == layout.PANEL_W, (
            f"non-stride focus blit {(x, w)} risks the fbtft wedge"
        )


def test_enter_without_focus_is_noop(runtime: Runtime) -> None:
    runtime.handle(Select())
    assert runtime.screen.id == "menu"


def test_non_screen_action_goes_to_callback() -> None:
    calls: list[str] = []
    rt = Runtime(FakeFB(), FakeReader(), screens_dir=SCREENS, on_action=calls.append)
    rt.show(SCREENS / "menu.yaml", push=False)
    rt.dispatch("toolkit:nmap")
    assert calls == ["toolkit:nmap"]
    assert rt.screen.id == "menu"


def test_run_loop_polls_and_unblanks(runtime: Runtime) -> None:
    class StopAfter(FakeReader):
        def __init__(self, rt: Runtime) -> None:
            super().__init__([[TouchTap(200, 50)]])  # tile-explore
            self.rt = rt
            self.calls = 0

        def poll(self, timeout: float | None = 0.0) -> list:
            self.calls += 1
            if self.calls >= 3:
                self.rt.running = False
            return super().poll(timeout)

    runtime.reader = StopAfter(runtime)
    runtime.run()
    assert runtime.screen.id == "explore"
    assert runtime.fb.unblanks >= 1  # unblank is throttled (not every tick), but fires


def test_all_placeholder_screens_load_and_render() -> None:
    for name in ("explore", "network", "controls", "settings", "power", "netmodes", "welcome"):
        rt = Runtime(FakeFB(), FakeReader(), screens_dir=SCREENS)
        rt.show(SCREENS / f"{name}.yaml", push=False)
        assert rt.screen.id == name
        # every sub-screen has a bottom-bar Back that pops history.
        assert any(r.touch and r.touch["action"] == "back" for r in rt.screen.regions)


def test_screen_source_overrides_yaml_for_dynamic_screens() -> None:
    from src.fb import panels

    rt = Runtime(FakeFB(), FakeReader(), screens_dir=SCREENS, screen_source=panels.screen_source)
    rt.show(SCREENS / "menu.yaml", push=False)
    rt.dispatch("screen:controls")  # dynamic panel, not controls.yaml
    assert rt.screen.id == "controls"
    assert rt.screen_path is None  # built in memory, not the YAML file
    assert any(r.id == "tile-wifi" for r in rt.screen.regions)  # live control tiles
    rt.dispatch("back")
    assert rt.screen.id == "menu"


def test_statusbar_wifi_icon_is_tap_only_and_opens_network() -> None:
    from src.fb import layout, panels

    rt = Runtime(FakeFB(), FakeReader(), screens_dir=SCREENS, screen_source=panels.screen_source)
    rt.show(SCREENS / "menu.yaml", push=False)
    # the status-bar icon is NOT in the D-pad focus cycle (tap-only strip)
    assert all(r.rect[1] >= layout.STATUSBAR_H for r in rt.focusables)
    # tapping it (top-left, inside the status bar) opens the Network page
    rt.handle(TouchTap(layout.MARGIN + 4, layout.STATUSBAR_H // 2))
    assert rt.screen.id == "network"


def test_statusbar_clipboard_icon_opens_clipboard_page() -> None:
    from src.fb import layout, panels

    # the clipboard segment only appears when there's a count -> give it one
    providers = {"clipcount": lambda: "2", "clock": lambda: "9:41", "netstate": lambda: "on"}
    rt = Runtime(
        FakeFB(),
        FakeReader(),
        screens_dir=SCREENS,
        screen_source=panels.screen_source,
        providers=providers,
    )
    rt.show(SCREENS / "menu.yaml", push=False)
    clip = next(r for r in rt.screen.regions if r.id == "sb-clip-icon")
    cx = clip.rect[0] + clip.rect[2] // 2
    rt.handle(TouchTap(cx, layout.STATUSBAR_H // 2))
    assert rt.screen.id == "clipboard"


def test_battery_segment_absent_without_a_battery() -> None:
    from src.fb import panels

    # no batt provider -> no battery icon on the strip (the deck's real case)
    providers = {"clock": lambda: "9:41", "netstate": lambda: "on", "batt": lambda: ""}
    rt = Runtime(
        FakeFB(),
        FakeReader(),
        screens_dir=SCREENS,
        screen_source=panels.screen_source,
        providers=providers,
    )
    rt.show(SCREENS / "menu.yaml", push=False)
    ids = {r.id for r in rt.screen.regions}
    assert "sb-bat-icon" not in ids and "sb-net" in ids and "sb-clock" in ids


def test_clip_entry_opens_the_modal(monkeypatch) -> None:
    from src.fb import panels
    from src.services.clipboard import ClipboardState, ClipEntry

    monkeypatch.setattr(
        "src.services.clipboard.ClipboardStore.load",
        lambda self: ClipboardState(entries=[ClipEntry(value="secret-token-value")]),
    )
    rt = Runtime(FakeFB(), FakeReader(), screens_dir=SCREENS, screen_source=panels.screen_source)
    rt.show(SCREENS / "menu.yaml", push=False)
    rt.dispatch("clip:0")
    assert rt.modal is not None  # the paste/copy popup is the modal
    msg = next(r for r in rt.modal.regions if r.id == "modal-message")
    assert "secret-token-value" in msg.text["value"]


def test_screen_source_falls_back_to_yaml_when_none() -> None:
    from src.fb import panels

    rt = Runtime(FakeFB(), FakeReader(), screens_dir=SCREENS, screen_source=panels.screen_source)
    rt.show(SCREENS / "menu.yaml", push=False)
    rt.dispatch("screen:power")  # panels returns None -> loads power.yaml
    assert rt.screen.id == "power"
    assert rt.screen_path is not None  # a real file


# --- pagination -------------------------------------------------------------


def test_explore_paginates_and_back_pops_history(runtime: Runtime) -> None:
    runtime.handle(TouchTap(200, 50))  # menu tile-explore -> explore
    assert runtime.screen.id == "explore"
    assert runtime.page == 0 and runtime.pages == 4
    blits = runtime.fb.full_blits
    runtime.dispatch("page:next")
    assert runtime.page == 1 and runtime.fb.full_blits == blits + 1  # re-rendered
    runtime.dispatch("page:next")
    assert runtime.page == 2
    runtime.dispatch("page:prev")
    assert runtime.page == 1
    # tiles reflect the current page (page 1 => 7th item onward)
    assert any(r.id == "tile-sniff" for r in runtime.screen.regions)
    runtime.dispatch("back")
    assert runtime.screen.id == "menu"


def test_page_prev_at_first_page_is_noop(runtime: Runtime) -> None:
    runtime.show(SCREENS / "explore.yaml", push=False)
    blits = runtime.fb.full_blits
    runtime.dispatch("page:prev")  # already on page 0
    assert runtime.page == 0 and runtime.fb.full_blits == blits  # no re-render


def test_page_next_clamps_at_last_page(runtime: Runtime) -> None:
    runtime.show(SCREENS / "explore.yaml", push=False)
    for _ in range(10):
        runtime.dispatch("page:next")
    assert runtime.page == runtime.pages - 1


def test_navigation_resets_page(runtime: Runtime) -> None:
    runtime.show(SCREENS / "explore.yaml", push=False)
    runtime.dispatch("page:next")
    assert runtime.page == 1
    runtime.show(SCREENS / "network.yaml")
    assert runtime.page == 0 and runtime.pages == 1


# --- live bindings ----------------------------------------------------------


class FakeClock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def _live_runtime(values: dict[str, str], clock: FakeClock) -> Runtime:
    providers = {k: (lambda k=k: values[k]) for k in values}
    rt = Runtime(
        FakeFB(),
        FakeReader(),
        screens_dir=SCREENS,
        providers=providers,
        time_fn=clock,
    )
    rt.show(SCREENS / "menu.yaml", push=False)
    return rt


def _sb_values() -> dict[str, str]:
    return {"netstate": "off", "batt": "88%", "clock": "08:15", "clipcount": "", "jobs": ""}


def test_bindings_resolved_in_first_frame() -> None:
    rt = _live_runtime(_sb_values(), FakeClock())
    # the net icon state resolves once at build (not in the tick list); the text
    # segments (batt/clip/jobs/clock) are the live-refreshing regions.
    assert "sb-net" not in {live.region.id for live in rt.live}
    assert {"sb-bat", "sb-clock"} <= {live.region.id for live in rt.live}
    net = next(r for r in rt.screen.regions if r.id == "sb-net")
    assert net.icon["state"] == "off"  # {netstate} resolved -> grey wifi
    assert next(r for r in rt.screen.regions if r.id == "sb-bat").text["value"] == "88%"
    assert next(r for r in rt.screen.regions if r.id == "sb-clock").text["value"] == "08:15"


def test_tick_repaints_only_when_value_changes() -> None:
    values = _sb_values()
    clock = FakeClock()
    rt = _live_runtime(values, clock)
    before = len(rt.fb.rect_blits)

    clock.t += 0.5  # nothing due yet
    rt.tick()
    assert len(rt.fb.rect_blits) == before

    values["clock"] = "08:16"
    clock.t += 3  # sb-clock now due
    rt.tick()
    assert len(rt.fb.rect_blits) == before + 1  # exactly the changed region
    assert next(r for r in rt.screen.regions if r.id == "sb-clock").text["value"] == "08:16"


def test_tick_no_repaint_when_values_stable() -> None:
    clock = FakeClock()
    rt = _live_runtime(_sb_values(), clock)
    before = len(rt.fb.rect_blits)
    clock.t += 100  # everything due, but nothing changed
    rt.tick()
    assert len(rt.fb.rect_blits) == before


def test_runtime_without_providers_has_no_live_regions(runtime: Runtime) -> None:
    assert runtime.live == []
    runtime.tick()  # no-op, must not raise


def test_connected_rss_icon_animates_on_tick() -> None:
    clock = FakeClock()
    rt = _live_runtime({**_sb_values(), "netstate": "on"}, clock)
    assert any(r.id == "sb-net" for r in rt.anim)  # connected RSS is animated
    before = len(rt.fb.rect_blits)
    clock.t += 1.0  # advance past a frame boundary at the (slow) anim rate
    rt.tick()
    assert len(rt.fb.rect_blits) > before  # the RSS waves repainted


def test_disconnected_rss_icon_does_not_animate() -> None:
    rt = _live_runtime({**_sb_values(), "netstate": "off"}, FakeClock())
    assert not any(r.id == "sb-net" for r in rt.anim)  # grey RSS holds still


# --- dynamic Explore category drill-down ------------------------------------


def _cat_runtime() -> Runtime:
    from src.fb import catalog

    rt = Runtime(
        FakeFB(),
        FakeReader(),
        screens_dir=SCREENS,
        category_source=catalog.category_screen,
        tool_source=catalog.tool_screen,
    )
    rt.show(SCREENS / "menu.yaml", push=False)
    return rt


def test_full_drill_down_and_back_chain() -> None:
    # menu -> explore -> category -> tool, then Back all the way out. Exercises
    # history restoring a built screen (category) from a built screen (tool).
    rt = _cat_runtime()
    rt.show(SCREENS / "explore.yaml")  # menu -> explore
    rt.dispatch("cat:recon")  # -> category (built)
    assert rt.screen.id == "cat-recon"
    rt.dispatch("tool:recon:recon-nmap")  # -> tool detail (built, from built)
    assert rt.screen.id == "tool-recon-nmap"
    rt.dispatch("back")  # -> category, restored from stored source
    assert rt.screen.id == "cat-recon" and rt.pages == 2
    rt.dispatch("back")  # -> explore
    assert rt.screen.id == "explore"
    rt.dispatch("back")  # -> menu
    assert rt.screen.id == "menu" and rt.history == []


def test_cat_action_opens_tool_screen_and_back_returns_to_explore() -> None:
    rt = _cat_runtime()
    rt.show(SCREENS / "explore.yaml")  # menu -> explore (explore pushed nothing yet)
    rt.dispatch("cat:recon")  # a category tile
    assert rt.screen.id == "cat-recon"
    from src.toolkit import build_explore

    expected = len(next(c for c in build_explore() if c.id == "recon").items)
    assert rt.pages >= 2 and len(rt.source.items) == expected  # paginated
    assert rt.screen_path is None  # built in memory, not a file
    rt.dispatch("back")
    assert rt.screen.id == "explore"  # returns to the file screen


def test_cat_screen_paginates_tools() -> None:
    rt = _cat_runtime()
    rt.dispatch("cat:recon")
    assert rt.page == 0
    rt.dispatch("page:next")
    assert rt.page == 1 and rt.screen.id == "cat-recon"


def test_unknown_category_is_still_backable() -> None:
    rt = _cat_runtime()
    rt.show(SCREENS / "explore.yaml")
    rt.dispatch("cat:ghost")
    assert rt.screen.id == "cat-ghost"
    rt.dispatch("back")
    assert rt.screen.id == "explore"


# ── settings edits (set:<page>:<op>) ─────────────────────────────────────────


def _settings_page(rows: int = 8) -> dict:
    """A built page with a paginated grid, for reshow page/focus assertions."""
    return {
        "id": "settings-page",
        "background": "bg",
        "chrome": {"kind": "nav", "title": "PAGE"},
        "regions": [
            {
                "id": "grid",
                "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"],
                "grid": {"columns": 1, "rows": 3, "gap": "GAP"},
            }
        ],
        "items": [{"id": str(i), "label": f"row {i}", "action": f"set:x:{i}"} for i in range(rows)],
    }


def _settings_runtime(action=None, command=None) -> tuple[Runtime, list[str]]:
    seen: list[str] = []

    def settings_action(rest: str) -> dict | None:
        seen.append(rest)
        return _settings_page() if action is None else action(rest)

    rt = Runtime(
        FakeFB(),
        FakeReader(),
        screens_dir=SCREENS,
        settings_action=settings_action,
        settings_command=command,
    )
    rt.show(SCREENS / "menu.yaml", push=False)
    return rt, seen


def test_set_action_repaints_the_page_without_pushing_history() -> None:
    rt, seen = _settings_runtime()
    blits = rt.fb.full_blits
    rt.dispatch("set:clock:format")
    assert seen == ["clock:format"]
    assert rt.screen is not None and rt.screen.id == "settings-page"
    assert rt.fb.full_blits > blits
    assert rt.history == []  # an edit is a refresh, not a navigation


def test_set_action_keeps_the_current_page_and_focus() -> None:
    """Cycling a value on page 3 must not throw the user back to page 1."""
    rt, _ = _settings_runtime()
    rt.dispatch("set:input:button:A")  # enter the built page
    rt.dispatch("page:next")
    rt._set_focus(1)
    assert (rt.page, rt.focus) == (1, 1)
    rt.dispatch("set:input:button:B")  # edit from page 2
    assert (rt.page, rt.focus) == (1, 1)


def test_reshow_clamps_a_page_that_no_longer_exists() -> None:
    """A rebuild can shrink the list (a device dropped); the page index follows."""
    pages = [_settings_page(8), _settings_page(2)]
    rt, _ = _settings_runtime(action=lambda rest: pages.pop(0))
    rt.dispatch("set:input:button:A")
    rt.dispatch("page:next")
    rt.dispatch("page:next")
    assert rt.page == 2
    rt.dispatch("set:input:button:B")  # rebuild with only one page of items
    assert rt.page == 0 and rt.pages == 1


def test_theme_edit_reloads_the_palette(monkeypatch: pytest.MonkeyPatch) -> None:
    rt, _ = _settings_runtime()
    reloads: list[int] = []
    monkeypatch.setattr(rt, "reload_colors", lambda: reloads.append(1))
    rt.dispatch("set:clock:format")
    assert reloads == []  # only theme ops need the palette re-read
    rt.dispatch("set:theme:palette")
    assert reloads == [1]


def test_reload_colors_applies_to_the_compositor(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    colors = tmp_path / "fb-colors.json"
    colors.write_text(json.dumps({"accent": "#ff00ff"}))
    monkeypatch.setenv("CYBERDECK_FB_COLORS", str(colors))
    rt, _ = _settings_runtime()
    rt.reload_colors()
    assert rt.prefs["accent"] == "#ff00ff"
    assert rt.comp.prefs is rt.prefs


def test_terminal_ops_take_precedence_over_the_edit_hook() -> None:
    rt, seen = _settings_runtime(
        command=lambda rest: ("echo hi", "vpn") if rest == "vpn:up" else None
    )
    rt.dispatch("set:vpn:up")
    try:
        assert rt.terminal is not None  # ran in the terminal
        assert seen == []  # and never reached settings_action
    finally:
        if rt.terminal is not None:
            rt.terminal.close()


def test_unhandled_setting_leaves_the_screen_alone() -> None:
    rt, _ = _settings_runtime(action=lambda rest: None)
    rt.dispatch("set:clock:nope")
    assert rt.screen is not None and rt.screen.id == "menu"


def test_set_without_a_hook_is_a_no_op() -> None:
    rt = Runtime(FakeFB(), FakeReader(), screens_dir=SCREENS)
    rt.show(SCREENS / "menu.yaml", push=False)
    rt.dispatch("set:clock:format")  # no settings_action wired
    assert rt.screen is not None and rt.screen.id == "menu"


# ── screensaver (idle -> rain -> wake) ───────────────────────────────────────


def _saver_runtime(cfg=None, clock=None):
    from src.fb.screensaver import Screensaver
    from src.services.prefs import ScreensaverConfig

    fb = FakeFB()
    fb.unblank = lambda: None  # FakeFB counts unblanks; the saver pokes its own
    saver = Screensaver(fb, cfg or ScreensaverConfig(idle_seconds=30))
    rt = Runtime(fb, FakeReader(), screens_dir=SCREENS, screensaver=saver, time_fn=clock)
    rt.show(SCREENS / "menu.yaml", push=False)
    return rt, saver


class Clock:
    """A hand-cranked monotonic clock so idle timing is exact, not slept for."""

    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def test_idle_trips_the_screensaver() -> None:
    clock = Clock()
    rt, saver = _saver_runtime(clock=clock)
    rt._idle_check(clock.t)
    assert not saver.active  # nothing has been idle yet
    clock.t += 30
    rt._idle_check(clock.t)
    assert saver.active


def test_input_defers_the_trip() -> None:
    from src.fb.input import Nav

    clock = Clock()
    rt, saver = _saver_runtime(clock=clock)
    clock.t += 29
    rt.handle(Nav("down"))  # activity resets the countdown
    clock.t += 29
    rt._idle_check(clock.t)
    assert not saver.active


def test_a_modal_blocks_the_screensaver() -> None:
    """A dialog is waiting on an answer — don't paint rain over the question."""
    clock = Clock()
    rt, saver = _saver_runtime(clock=clock)
    rt.dispatch("pow:reboot")  # opens a confirm
    clock.t += 60
    rt._idle_check(clock.t)
    assert not saver.active and rt.modal is not None


def test_any_event_wakes_and_is_swallowed() -> None:
    from src.fb.input import TouchTap

    clock = Clock()
    rt, saver = _saver_runtime(clock=clock)
    clock.t += 30
    rt._idle_check(clock.t)
    assert saver.active
    blits = rt.fb.full_blits
    rt.handle(TouchTap(200, 50))  # would normally open Explore
    assert not saver.active
    assert rt.screen.id == "menu"  # the waking tap did not also activate a tile
    assert rt.fb.full_blits > blits  # the screen underneath was repainted


def test_disabled_screensaver_never_trips() -> None:
    from src.services.prefs import ScreensaverConfig

    clock = Clock()
    rt, saver = _saver_runtime(ScreensaverConfig(mode="off"), clock=clock)
    clock.t += 10_000
    rt._idle_check(clock.t)
    assert not saver.active


def test_focus_ring_is_not_painted_under_the_rain() -> None:
    clock = Clock()
    rt, saver = _saver_runtime(clock=clock)
    clock.t += 30
    rt._idle_check(clock.t)
    rt.focus = 0  # pretend a move was pending when it tripped
    rt._shown_focus = None
    rect_blits = len(rt.fb.rect_blits)
    rt._refresh_focus(clock.t)
    assert len(rt.fb.rect_blits) == rect_blits


# ── the command editor (run: -> line editor -> PTY) ──────────────────────────


@pytest.fixture
def edit_runtime():
    """A runtime whose launches are captured instead of forked."""
    launched: list[tuple[str, str]] = []
    rt = Runtime(
        FakeFB(),
        FakeReader(),
        screens_dir=SCREENS,
        command_source=lambda cat, tool: ("nmap -sV", "nmap"),
    )
    rt._launch_terminal = lambda command, title: launched.append((command, title))
    rt.show(SCREENS / "menu.yaml", push=False)
    rt.launched = launched
    return rt


def _type(rt: Runtime, text: str) -> None:
    """Type *text* on a real keyboard, one Key event per character."""
    from src.fb.input import Key

    for ch in text:
        rt.handle(Key("space" if ch == " " else ch, ch))


def test_run_opens_the_editor_prefilled_with_the_command(edit_runtime: Runtime) -> None:
    """The catalogue command is a starting point — `nmap` with no target is useless."""
    edit_runtime.dispatch("run:recon:nmap")
    assert edit_runtime.screen.id == "editline"
    assert edit_runtime.edit is not None
    assert edit_runtime.edit.line.text == "nmap -sV"
    assert edit_runtime.launched == []  # nothing has been spawned yet


def test_the_run_button_starts_focused(edit_runtime: Runtime) -> None:
    """So a tool that needs no arguments is still one press away."""
    edit_runtime.dispatch("run:recon:nmap")
    assert edit_runtime.focusables[edit_runtime.focus].id == "btn-run"


def test_typing_then_running_launches_the_edited_line(edit_runtime: Runtime) -> None:
    edit_runtime.dispatch("run:recon:nmap")
    _type(edit_runtime, " 10.0.0.0/24")
    edit_runtime.dispatch("ed:run")
    assert edit_runtime.launched == [("nmap -sV 10.0.0.0/24", "nmap")]
    assert edit_runtime.edit is None


def test_tapping_a_key_types_it(edit_runtime: Runtime) -> None:
    edit_runtime.dispatch("run:recon:nmap")
    key = next(r for r in edit_runtime.screen.regions if r.touch and r.touch["action"] == "ed:ch:q")
    x, y, w, h = key.rect
    edit_runtime.handle(TouchTap(x + w // 2, y + h // 2))
    assert edit_runtime.edit.line.text == "nmap -sVq"


def test_enter_runs_the_line(edit_runtime: Runtime) -> None:
    from src.fb.input import Key

    edit_runtime.dispatch("run:recon:nmap")
    edit_runtime.handle(Key("enter"))
    assert edit_runtime.launched == [("nmap -sV", "nmap")]


def test_back_cancels_without_launching(edit_runtime: Runtime) -> None:
    edit_runtime.dispatch("run:recon:nmap")
    edit_runtime.handle(Back())
    assert edit_runtime.launched == []
    assert edit_runtime.edit is None  # the session goes with the screen
    assert edit_runtime.screen.id == "menu"


def test_an_emptied_line_cancels_rather_than_running_nothing(edit_runtime: Runtime) -> None:
    from src.fb.input import Key

    edit_runtime.dispatch("run:recon:nmap")
    for _ in range(len("nmap -sV")):
        edit_runtime.handle(Key("backspace"))
    edit_runtime.dispatch("ed:run")
    assert edit_runtime.launched == []
    assert edit_runtime.screen.id == "menu"


def test_running_returns_to_the_screen_the_editor_opened_over() -> None:
    """Otherwise Back from a finished tool lands on a dead editor."""
    launched: list[str] = []
    rt = Runtime(
        FakeFB(),
        FakeReader(),
        screens_dir=SCREENS,
        command_source=lambda cat, tool: ("true", "quick"),
        tool_source=lambda cat, tool: {
            "id": "tool-x",
            "background": "bg",
            "chrome": {"kind": "standard", "title": "TOOL"},
            "regions": [
                {"id": "c", "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"], "fill": "surface"}
            ],
        },
    )
    rt._launch_terminal = lambda command, title: launched.append(command)
    rt.show(SCREENS / "menu.yaml", push=False)
    rt.dispatch("tool:recon:x")
    rt.dispatch("run:recon:x")
    rt.dispatch("ed:run")
    assert launched == ["true"]
    assert rt.screen.id == "tool-x"  # not the spent editor


def test_arrow_keys_move_the_caret_not_the_focus(edit_runtime: Runtime) -> None:
    """Someone on a keyboard is typing a command, not driving the on-screen keys."""
    from src.fb.input import Key

    edit_runtime.dispatch("run:recon:nmap")
    focused = edit_runtime.focus
    edit_runtime.handle(Key("left"))
    edit_runtime.handle(Key("left"))
    assert edit_runtime.edit.line.cursor == len("nmap -sV") - 2
    assert edit_runtime.focus == focused  # the ring did not move
    _type(edit_runtime, "XY")
    assert edit_runtime.edit.line.text == "nmap -XYsV"


def test_the_joystick_still_drives_the_on_screen_keys(edit_runtime: Runtime) -> None:
    """Nav comes from the controller; only Key events are claimed for the buffer."""
    edit_runtime.dispatch("run:recon:nmap")
    before = edit_runtime.focus
    edit_runtime.handle(Nav("up"))
    assert edit_runtime.focus != before
    assert edit_runtime.edit.line.cursor == len("nmap -sV")  # and typed nothing


def test_ctrl_and_alt_combos_are_not_typed(edit_runtime: Runtime) -> None:
    from src.fb.input import Key

    edit_runtime.dispatch("run:recon:nmap")
    edit_runtime.handle(Key("c", "c", ctrl=True))
    assert edit_runtime.edit.line.text == "nmap -sV"


def test_esc_leaves_the_editor(edit_runtime: Runtime) -> None:
    from src.fb.input import Key

    edit_runtime.dispatch("run:recon:nmap")
    edit_runtime.handle(Key("esc"))
    assert edit_runtime.edit is None and edit_runtime.launched == []


def test_a_layer_switch_keeps_the_typed_line(edit_runtime: Runtime) -> None:
    edit_runtime.dispatch("run:recon:nmap")
    _type(edit_runtime, " -p-")
    edit_runtime.dispatch("ed:layer:sym")
    assert edit_runtime.edit.layer == "sym"
    assert edit_runtime.edit.line.text == "nmap -sV -p-"
    edit_runtime.dispatch("ed:layer:sym")  # its own key leads back
    assert edit_runtime.edit.layer == "abc"


def test_a_keystroke_repaints_only_the_field_band(edit_runtime: Runtime) -> None:
    """A full repaint per keypress would be a full-frame SPI write per keypress."""
    from src.fb import editline, layout

    edit_runtime.dispatch("run:recon:nmap")
    full, rects = edit_runtime.fb.full_blits, len(edit_runtime.fb.rect_blits)
    _type(edit_runtime, "x")
    assert edit_runtime.fb.full_blits == full
    assert len(edit_runtime.fb.rect_blits) == rects + 1
    x, y, w, h = edit_runtime.fb.rect_blits[-1]
    assert (x, w) == (0, layout.PANEL_W)  # full-width: the only safe fbtft shape
    # ...and only the caret's *row* band, not the whole field: typing at the end
    # of a line changes one row, and the field can own most of the panel.
    field = next(r for r in edit_runtime.screen.regions if r.id == editline.FIELD_ID)
    assert y >= field.rect[1]
    assert y + h <= field.rect[1] + field.rect[3]
    assert h <= editline.CELL_H + 2


def test_a_full_repaint_keeps_the_typed_line(edit_runtime: Runtime) -> None:
    """`expand` deep-copies, so the buffer has to be written back to the source."""
    from src.fb import editline

    edit_runtime.dispatch("run:recon:nmap")
    _type(edit_runtime, " -p-")
    edit_runtime._render_page()  # what a screensaver wake does
    shown = next(r for r in edit_runtime.screen.regions if r.id == editline.row_id(0))
    assert shown.text["value"] == "nmap -sV -p-"


def test_the_editor_screen_id_matches_the_module() -> None:
    """The runtime spots its own editor by id without importing the module."""
    from src.fb import editline
    from src.fb.runtime import EDIT_SCREEN_ID

    assert EDIT_SCREEN_ID == editline.SCREEN_ID


def test_an_edit_op_with_no_open_editor_is_ignored(runtime: Runtime) -> None:
    runtime.dispatch("ed:ch:q")  # a stale tap after the editor closed
    assert runtime.screen.id == "menu"


# ── remembering what was run ─────────────────────────────────────────────────


class FakeStore:
    """The two calls the runtime makes on a CommandHistoryStore."""

    def __init__(self, known: dict[str, str] | None = None, *, broken: bool = False) -> None:
        self.known = dict(known or {})
        self.broken = broken

    def recall(self, key: str) -> str | None:
        if self.broken:
            raise OSError("unreadable")
        return self.known.get(key)

    def remember(self, key: str, command: str) -> None:
        self.known[key] = command


def _remembering_runtime(store: FakeStore) -> Runtime:
    rt = Runtime(
        FakeFB(),
        FakeReader(),
        screens_dir=SCREENS,
        command_source=lambda cat, tool: ("nmap -sV", "nmap"),
        command_store=store,
    )
    rt._launch_terminal = lambda command, title: rt.launched.append(command)
    rt.launched = []
    rt.show(SCREENS / "menu.yaml", push=False)
    return rt


def test_the_edited_line_is_remembered(edit_runtime: Runtime) -> None:
    store = FakeStore()
    rt = _remembering_runtime(store)
    rt.dispatch("run:recon:nmap")
    _type(rt, " 10.0.0.1")
    rt.dispatch("ed:run")
    assert store.known == {"recon:nmap": "nmap -sV 10.0.0.1"}


def test_a_remembered_line_prefills_the_field() -> None:
    """A repeat scan should be one press, not a retyped target."""
    rt = _remembering_runtime(FakeStore({"recon:nmap": "nmap -sV 10.0.0.1"}))
    rt.dispatch("run:recon:nmap")
    assert rt.edit.line.text == "nmap -sV 10.0.0.1"


def test_an_unremembered_tool_falls_back_to_the_catalogue() -> None:
    rt = _remembering_runtime(FakeStore({"wifi:other": "airodump-ng wlan0"}))
    rt.dispatch("run:recon:nmap")
    assert rt.edit.line.text == "nmap -sV"


def test_an_unreadable_history_does_not_block_a_run() -> None:
    rt = _remembering_runtime(FakeStore(broken=True))
    rt.dispatch("run:recon:nmap")
    assert rt.edit is not None and rt.edit.line.text == "nmap -sV"


def test_without_a_store_every_run_starts_from_the_catalogue(edit_runtime: Runtime) -> None:
    edit_runtime.dispatch("run:recon:nmap")
    _type(edit_runtime, " -p-")
    edit_runtime.dispatch("ed:run")
    edit_runtime.dispatch("run:recon:nmap")
    assert edit_runtime.edit.line.text == "nmap -sV"


# ── background jobs (BG detach / reattach) ───────────────────────────────────


def _pump_until_exit(controller, timeout: float = 5.0) -> None:
    """Drive the emulator until the child has exited (a real fork/exec races)."""
    import time

    deadline = time.monotonic() + timeout
    while not controller.exited and time.monotonic() < deadline:
        controller.pump()
        time.sleep(0.01)
    assert controller.exited, "the child never exited"


@pytest.fixture
def bg_runtime():
    """A runtime whose tools are trivial shell commands, cleaned up after."""
    rt = Runtime(
        FakeFB(),
        FakeReader(),
        screens_dir=SCREENS,
        command_source=lambda cat, tool: ("sleep 30", f"{cat}/{tool}"),
    )
    rt.show(SCREENS / "menu.yaml", push=False)
    yield rt
    for controller in list(rt.background.values()):
        controller.close()
    if rt.terminal is not None:
        rt.terminal.close()


def test_bg_detaches_the_tool_and_frees_the_panel(bg_runtime: Runtime) -> None:
    _run_tool(bg_runtime, "run:recon:nmap")
    assert bg_runtime.terminal is not None
    bg_runtime._background_terminal()
    assert bg_runtime.terminal is None  # the panel is back
    assert bg_runtime.screen.id == "menu"
    jobs = bg_runtime.background_jobs()
    assert len(jobs) == 1
    _job_id, title, running = jobs[0]
    assert title == "recon/nmap" and running


def test_bg_button_tap_detaches(bg_runtime: Runtime) -> None:
    from src.fb.input import TouchTap
    from src.fb.terminal import BG_W, BG_X

    _run_tool(bg_runtime, "run:recon:nmap")
    frame = bg_runtime.terminal.frame
    from src.fb import layout

    bg_runtime.handle(TouchTap(BG_X + BG_W // 2, layout.BTN_Y + layout.BTN_H // 2))
    assert bg_runtime.terminal is None and len(bg_runtime.background) == 1
    assert frame is not None


def test_a_detached_tool_keeps_running_and_reattaches(bg_runtime: Runtime) -> None:
    _run_tool(bg_runtime, "run:recon:nmap")
    controller = bg_runtime.terminal
    bg_runtime._background_terminal()
    bg_runtime._pump_terminals()  # the loop keeps advancing it off-panel
    assert not controller.exited
    assert not controller.visible

    job_id = bg_runtime.background_jobs()[0][0]
    bg_runtime.dispatch(f"set:jobs:open:{job_id}")
    assert bg_runtime.terminal is controller and controller.visible


def test_back_on_a_reattached_job_kills_and_forgets_it(bg_runtime: Runtime) -> None:
    from src.fb.input import Back

    _run_tool(bg_runtime, "run:recon:nmap")
    bg_runtime._background_terminal()
    job_id = bg_runtime.background_jobs()[0][0]
    bg_runtime.dispatch(f"set:jobs:open:{job_id}")
    bg_runtime.handle(Back())
    assert bg_runtime.terminal is None and bg_runtime.background == {}


def test_jobs_screen_lists_detached_terminals(bg_runtime: Runtime) -> None:
    _run_tool(bg_runtime, "run:recon:nmap")
    bg_runtime._background_terminal()
    bg_runtime.dispatch("screen:jobs")
    assert bg_runtime.screen.id == "jobs"
    actions = [item.action for item in bg_runtime.source.items]
    job_id = bg_runtime.background_jobs()[0][0]
    assert actions == ["set:jobs:refresh", f"set:jobs:open:{job_id}"]


def test_backgrounding_is_capped(bg_runtime: Runtime) -> None:
    from src.fb.runtime import MAX_BACKGROUND

    for i in range(MAX_BACKGROUND):
        _run_tool(bg_runtime, f"run:recon:tool{i}")
        bg_runtime._background_terminal()
    assert len(bg_runtime.background) == MAX_BACKGROUND

    _run_tool(bg_runtime, "run:recon:onemore")
    bg_runtime._background_terminal()
    assert bg_runtime.modal is not None  # refused with an explanation
    assert bg_runtime.terminal is not None  # and the tool is still on the panel
    assert len(bg_runtime.background) == MAX_BACKGROUND
    bg_runtime.close_modal(True)


def test_backgrounding_a_finished_tool_just_closes_it() -> None:
    rt = Runtime(
        FakeFB(),
        FakeReader(),
        screens_dir=SCREENS,
        command_source=lambda cat, tool: ("true", "done-tool"),
    )
    rt.show(SCREENS / "menu.yaml", push=False)
    _run_tool(rt, "run:recon:quick")
    _pump_until_exit(rt.terminal)
    rt._background_terminal()
    assert rt.terminal is None and rt.background == {}


def test_a_second_bg_on_a_reattached_job_does_not_duplicate_it(bg_runtime: Runtime) -> None:
    _run_tool(bg_runtime, "run:recon:nmap")
    bg_runtime._background_terminal()
    job_id = bg_runtime.background_jobs()[0][0]
    bg_runtime.dispatch(f"set:jobs:open:{job_id}")
    bg_runtime._background_terminal()
    assert len(bg_runtime.background) == 1
    assert bg_runtime.terminal is None


def test_a_reattached_job_is_pumped_once_per_tick(bg_runtime: Runtime) -> None:
    """It's both `terminal` and a `background` entry — double-pumping it would
    double its blit rate, which is the SPI flood that wedges fbtft."""
    _run_tool(bg_runtime, "run:recon:nmap")
    bg_runtime._background_terminal()
    job_id = bg_runtime.background_jobs()[0][0]
    bg_runtime.dispatch(f"set:jobs:open:{job_id}")

    controller = bg_runtime.terminal
    real_pump, pumps = controller.pump, []

    def counting_pump() -> None:
        pumps.append(1)
        real_pump()

    controller.pump = counting_pump
    bg_runtime._pump_terminals()
    assert len(pumps) == 1


# ── terminal keyboard (the child owns Esc; Ctrl+Backspace is the HMI's) ──────


def test_ctrl_backspace_leaves_the_terminal(bg_runtime: Runtime) -> None:
    """With a keyboard attached this is the way out — Back is touch/B/soft-0."""
    from src.fb.input import Key

    _run_tool(bg_runtime, "run:recon:nmap")
    assert bg_runtime.terminal is not None
    bg_runtime.handle(Key("backspace", ctrl=True))
    assert bg_runtime.terminal is None
    assert bg_runtime.screen.id == "menu"


def test_bare_esc_reaches_the_child(bg_runtime: Runtime) -> None:
    """vim, less and htop all need Esc; a deck that eats it cannot run them."""
    from src.fb.input import Key

    _run_tool(bg_runtime, "run:recon:nmap")
    sent: list[bytes] = []
    bg_runtime.terminal.send = sent.append
    bg_runtime.handle(Key("esc"))
    assert sent == [b"\x1b"]
    assert bg_runtime.terminal is not None  # and it did NOT back out


def test_a_plain_backspace_still_edits(bg_runtime: Runtime) -> None:
    """Only the *ctrl* combo is claimed — unmodified backspace is the child's."""
    from src.fb.input import Key

    _run_tool(bg_runtime, "run:recon:nmap")
    sent: list[bytes] = []
    bg_runtime.terminal.send = sent.append
    bg_runtime.handle(Key("backspace"))
    assert bg_runtime.terminal is not None and sent == [b"\x7f"]


def test_ctrl_bracket_sends_a_literal_esc_to_the_child(bg_runtime: Runtime) -> None:
    """Ctrl+[ is 0x1b and must still pass through unchanged."""
    from src.fb.input import Key

    _run_tool(bg_runtime, "run:recon:nmap")
    sent: list[bytes] = []
    bg_runtime.terminal.send = sent.append
    bg_runtime.handle(Key("[", "[", ctrl=True))
    assert sent == [b"\x1b"]
    assert bg_runtime.terminal is not None


def test_the_terminal_bar_advertises_the_back_key() -> None:
    """An undiscoverable key binding is a bug — it has to be on the panel."""
    from src.fb.terminal import KEY_HINT, terminal_frame

    hint = next(r for r in terminal_frame("nmap").regions if r.id == "thint")
    assert hint.text["value"] == KEY_HINT
    assert "back" in KEY_HINT and "esc" not in KEY_HINT.lower()


def test_screensaver_hides_a_running_terminal_but_keeps_draining_it() -> None:
    """A chatty tool must keep being read while the rain is up, or it blocks on
    a full pipe — it just must not paint."""
    from src.fb.screensaver import Screensaver
    from src.services.prefs import ScreensaverConfig

    clock = Clock()
    fb = FakeFB()
    fb.unblank = lambda: None
    rt = Runtime(
        fb,
        FakeReader(),
        screens_dir=SCREENS,
        command_source=lambda cat, tool: ("sleep 30", "noisy"),
        screensaver=Screensaver(fb, ScreensaverConfig(idle_seconds=30)),
        time_fn=clock,
    )
    rt.show(SCREENS / "menu.yaml", push=False)
    try:
        _run_tool(rt, "run:recon:nmap")
        clock.t += 30
        rt._idle_check(clock.t)
        assert rt.saver.active
        assert rt.terminal is not None and not rt.terminal.visible  # still pumped, not painted

        rt._pump_terminals()  # must not paint over the rain
        rt.handle(Back())  # wake
        assert not rt.saver.active and rt.terminal.visible  # back on the panel
    finally:
        if rt.terminal is not None:
            rt.terminal.close()


# ── CONTROLS toggles (C2) ────────────────────────────────────────────────────


def _ctl_runtime(result: object = "screen") -> tuple[Runtime, list]:
    """A runtime whose ctl_action records the op; ``result=None`` = can't do it."""
    from src.fb.panels import controls_screen

    calls: list = []

    def ctl(op: str):
        calls.append(op)
        return controls_screen() if result == "screen" else None

    rt = Runtime(FakeFB(), FakeReader(), screens_dir=SCREENS, ctl_action=ctl)
    rt.show(SCREENS / "menu.yaml", push=False)
    return rt, calls


def test_wifi_asks_before_it_drops_the_link() -> None:
    """It can cut the link the deck is deployed over — that deserves a question."""
    rt, calls = _ctl_runtime()
    rt.dispatch("ctl:wifi")
    assert rt.modal is not None and calls == []  # nothing done yet
    rt.close_modal(True)
    assert calls == ["wifi"]


def test_cancelling_wifi_leaves_the_radio_alone() -> None:
    rt, calls = _ctl_runtime()
    rt.dispatch("ctl:wifi")
    rt.close_modal(False)
    assert calls == []


def test_airplane_asks_too() -> None:
    """It blocks every radio at once, which is how a deck strands itself."""
    rt, calls = _ctl_runtime()
    rt.dispatch("ctl:airplane")
    assert rt.modal is not None
    rt.close_modal(True)
    assert calls == ["airplane"]


@pytest.mark.parametrize("op", ["bluetooth", "volume"])
def test_the_harmless_toggles_are_one_tap(op: str) -> None:
    """A confirm on every control turns the page into a dialog box."""
    rt, calls = _ctl_runtime()
    rt.dispatch(f"ctl:{op}")
    assert rt.modal is None
    assert calls == [op]


def test_a_control_this_deck_cannot_do_says_so() -> None:
    """Silence would leave a tile that looks live and does nothing."""
    rt, calls = _ctl_runtime(result=None)
    rt.dispatch("ctl:volume")
    assert calls == ["volume"]
    ids = {r.id for r in rt.modal.regions}
    assert "modal-confirm" in ids and "modal-cancel" not in ids  # an alert, nothing to cancel


def test_a_toggle_repaints_controls_with_what_it_reached() -> None:
    rt, _ = _ctl_runtime()
    rt.dispatch("ctl:bluetooth")
    assert rt.screen is not None and rt.screen.id == "controls"


def test_an_unwired_ctl_action_is_inert_not_fatal() -> None:
    """Every other injected hook degrades this way; ctl must not be the exception."""
    rt = Runtime(FakeFB(), FakeReader(), screens_dir=SCREENS)
    rt.show(SCREENS / "menu.yaml", push=False)
    rt.dispatch("ctl:bluetooth")  # no ctl_action wired
    assert rt.modal is None


# ── the status strip keeps up with the radios ────────────────────────────────


def test_a_wifi_association_updates_the_icon_without_navigating() -> None:
    """The bug: the deck sat showing a grey radio while Wi-Fi was up and working.

    Icon state resolves at build time and presence is a one-shot snapshot, so
    before this the strip was frozen until some navigation rebuilt the screen.
    """
    values = _sb_values()  # netstate "off" -> grey
    clock = FakeClock()
    rt = _live_runtime(values, clock)
    assert next(r for r in rt.screen.regions if r.id == "sb-net").icon["state"] == "off"

    values["netstate"] = "on"  # associated, with an IP
    clock.t += Runtime.SB_INTERVAL + 0.1
    rt.tick()
    assert next(r for r in rt.screen.regions if r.id == "sb-net").icon["state"] == "on"
    assert rt.screen.id == "menu"  # and it never left the screen to do it


def test_a_radio_coming_up_starts_the_icon_animating() -> None:
    """A connected RSS icon broadcasts; the grey one holds still."""
    values = _sb_values()
    clock = FakeClock()
    rt = _live_runtime(values, clock)
    assert not any(r.id == "sb-net" for r in rt.anim)

    values["netstate"] = "on"
    clock.t += Runtime.SB_INTERVAL + 0.1
    rt.tick()
    assert any(r.id == "sb-net" for r in rt.anim)


def test_a_bluetooth_connect_adds_an_icon_that_was_not_there() -> None:
    """Presence, not just state: with no BT device the icon doesn't exist at all."""
    values = {**_sb_values(), "bt": ""}
    clock = FakeClock()
    rt = _live_runtime(values, clock)
    assert not any(r.id == "sb-bt" for r in rt.screen.regions)

    values["bt"] = "on"  # a keyboard connects
    clock.t += Runtime.SB_INTERVAL + 0.1
    rt.tick()
    assert any(r.id == "sb-bt" for r in rt.screen.regions)


def test_the_strip_holds_still_when_the_radios_do() -> None:
    """Re-reading providers is cheap; redrawing at 3s forever is not."""
    clock = FakeClock()
    rt = _live_runtime(_sb_values(), clock)
    before = len(rt.fb.rect_blits)
    clock.t += Runtime.SB_INTERVAL * 5
    rt.tick()
    assert len(rt.fb.rect_blits) == before


def test_the_strip_repaint_is_full_width() -> None:
    """Partial-width blits are what wedge the fbtft SPI path."""
    from src.fb import layout

    values = _sb_values()
    clock = FakeClock()
    rt = _live_runtime(values, clock)
    values["netstate"] = "on"
    clock.t += Runtime.SB_INTERVAL + 0.1
    rt.tick()
    x, _y, w, _h = rt.fb.rect_blits[-1]
    assert (x, w) == (0, layout.PANEL_W)


def test_rebuilding_the_strip_does_not_freeze_the_clock() -> None:
    """`_bind_regions` writes rendered values back, so re-binding the *whole*
    screen would leave "08:15" where "{clock}" was and silently drop it."""
    values = _sb_values()
    clock = FakeClock()
    rt = _live_runtime(values, clock)

    values["netstate"] = "on"  # force a strip rebuild
    clock.t += Runtime.SB_INTERVAL + 0.1
    rt.tick()

    values["clock"] = "09:00"  # the clock must still be live afterwards
    clock.t += 5
    rt.tick()
    assert next(r for r in rt.screen.regions if r.id == "sb-clock").text["value"] == "09:00"
    assert {"sb-bat", "sb-clock"} <= {live.region.id for live in rt.live}


def test_the_icon_animation_blits_full_width() -> None:
    """This repaint runs for as long as the deck is connected, so of every blit
    in the HMI it is the one that must not be partial-width."""
    from src.fb import layout

    clock = FakeClock()
    rt = _live_runtime({**_sb_values(), "netstate": "on"}, clock)
    before = len(rt.fb.rect_blits)
    clock.t += 1.0
    rt.tick()
    assert len(rt.fb.rect_blits) > before
    for x, _y, w, _h in rt.fb.rect_blits[before:]:
        assert (x, w) == (0, layout.PANEL_W)
