# Tests — fb HMI runtime: navigation, focus cycling, dispatch

from __future__ import annotations

from pathlib import Path

import pytest

from src.fb.input import Back, Nav, Select, TouchTap
from src.fb.runtime import Runtime

SCREENS = Path(__file__).parent.parent / "screens"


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
    assert rt.pages == 2 and len(rt.source.items) == 12  # paginated tool list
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
