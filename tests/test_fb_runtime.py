# Tests — fb HMI runtime: navigation, focus cycling, dispatch

from __future__ import annotations

from pathlib import Path

import pytest

from src.fb.input import ButtonPress, TouchTap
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


def test_show_renders_full_frame(runtime: Runtime) -> None:
    assert runtime.screen is not None and runtime.screen.id == "menu"
    assert runtime.fb.full_blits == 1
    assert [r.id for r in runtime.focusables] == [
        "btn-explore",
        "btn-network",
        "btn-controls",
        "btn-settings",
    ]


def test_tap_navigates_and_esc_returns(runtime: Runtime) -> None:
    runtime.handle(TouchTap(80, 70))  # inside btn-explore
    assert runtime.screen.id == "explore"
    assert runtime.fb.full_blits == 2
    runtime.handle(ButtonPress("esc"))
    assert runtime.screen.id == "menu"
    assert runtime.history == []


def test_tap_on_dead_space_does_nothing(runtime: Runtime) -> None:
    runtime.handle(TouchTap(160, 10))  # statusbar: no touch action
    assert runtime.screen.id == "menu" and runtime.fb.full_blits == 1


def test_esc_at_root_is_noop(runtime: Runtime) -> None:
    runtime.handle(ButtonPress("esc"))
    assert runtime.screen.id == "menu"


def test_focus_cycle_and_enter(runtime: Runtime) -> None:
    runtime.handle(ButtonPress("down"))  # focus btn-explore
    assert runtime.focus == 0
    assert runtime.fb.rect_blits[-1] == (8, 28, 148, 96)
    runtime.handle(ButtonPress("down"))  # focus btn-network
    assert runtime.focus == 1
    # old region repainted (no ring) + new region repainted then ringed
    assert runtime.fb.rect_blits[-3:] == [
        (8, 28, 148, 96),
        (164, 28, 148, 96),
        (164, 28, 148, 96),
    ]
    runtime.handle(ButtonPress("enter"))
    assert runtime.screen.id == "network"
    assert runtime.focus is None  # focus resets on navigation


def test_focus_wraps_and_up_starts_at_end(runtime: Runtime) -> None:
    runtime.handle(ButtonPress("up"))
    assert runtime.focus == len(runtime.focusables) - 1
    runtime.handle(ButtonPress("down"))
    assert runtime.focus == 0


def test_enter_without_focus_is_noop(runtime: Runtime) -> None:
    runtime.handle(ButtonPress("enter"))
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
            super().__init__([[TouchTap(80, 70)]])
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
    assert runtime.fb.unblanks == 3


def test_all_placeholder_screens_load_and_render() -> None:
    for name in ("explore", "network", "controls", "settings"):
        rt = Runtime(FakeFB(), FakeReader(), screens_dir=SCREENS)
        rt.show(SCREENS / f"{name}.yaml", push=False)
        assert rt.screen.id == name
        assert any(r.touch and r.touch["action"] == "screen:menu" for r in rt.screen.regions)
