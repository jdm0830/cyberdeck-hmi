# Tests — fb HMI modal widget (build) + runtime overlay (open/dismiss/route)

from __future__ import annotations

from pathlib import Path

from src.fb import layout, modal
from src.fb.input import ButtonPress, TouchTap
from src.fb.models import ScreenDef
from src.fb.runtime import Runtime

SCREENS = Path(__file__).parent.parent / "screens"


def _built(m: modal.Modal) -> ScreenDef:
    return ScreenDef.model_validate(layout.apply(modal.build_modal(m))).resolve()


# --- widget -----------------------------------------------------------------


def test_confirm_modal_has_two_buttons_with_labels() -> None:
    s = _built(modal.Modal("Reboot", "Reboot the deck now?", confirm_label="Reboot"))
    cancel = next(r for r in s.regions if r.id == "modal-cancel")
    confirm = next(r for r in s.regions if r.id == "modal-confirm")
    assert cancel.touch["action"] == "modal:cancel" and cancel.text["value"] == "Cancel"
    assert confirm.touch["action"] == "modal:confirm" and confirm.text["value"] == "Reboot"
    title = next(r for r in s.regions if r.id == "modal-title")
    msg = next(r for r in s.regions if r.id == "modal-message")
    assert title.text["value"] == "Reboot"
    assert msg.text["value"] == "Reboot the deck now?"


def test_alert_modal_is_single_full_width_button() -> None:
    s = _built(modal.Modal("Done", "Saved.", cancel_label=None))
    buttons = [r for r in s.regions if r.touch]
    assert [b.id for b in buttons] == ["modal-confirm"]
    # spans the panel's inner width (no cancel half).
    assert buttons[0].rect[2] == modal.MODAL_W - 2 * modal._PAD


def test_modal_is_centered_on_the_panel() -> None:
    left, top, right, bottom = modal.modal_box()
    assert (left + right) // 2 == layout.PANEL_W // 2
    assert (top + bottom) // 2 == layout.PANEL_H // 2


def test_modal_panels_sit_above_screen_chrome() -> None:
    s = _built(modal.Modal("t", "m"))
    assert all(r.z >= 100 for r in s.regions)  # above statusbar (z=10)


# --- runtime overlay --------------------------------------------------------


class FakeFB:
    width, height = 320, 240

    def __init__(self) -> None:
        self.full_blits = 0
        self.rect_blits: list[tuple[int, int, int, int]] = []

    def blit_full(self, data: bytes) -> None:
        self.full_blits += 1

    def blit_rect(self, x: int, y: int, w: int, h: int, data: bytes) -> None:
        self.rect_blits.append((x, y, w, h))

    def unblank(self) -> None:
        pass


class FakeReader:
    def poll(self, timeout: float | None = 0.0) -> list:
        return []


def _runtime() -> Runtime:
    rt = Runtime(FakeFB(), FakeReader(), screens_dir=SCREENS)
    rt.show(SCREENS / "menu.yaml", push=False)
    return rt


def test_open_modal_blits_only_the_modal_box() -> None:
    rt = _runtime()
    full_before = rt.fb.full_blits
    rt.open_modal(modal.Modal("Reboot", "Reboot?"), on_result=lambda ok: None)
    assert rt.modal is not None
    assert rt.fb.full_blits == full_before  # no full redraw — just an overlay
    assert rt.fb.rect_blits[-1] == (18, 43, 284, 154)  # the modal box


def test_tap_confirm_fires_true_and_restores_screen() -> None:
    rt = _runtime()
    result: list[bool] = []
    rt.open_modal(modal.Modal("Reboot", "Reboot?", confirm_label="Reboot"), result.append)
    full_before = rt.fb.full_blits
    rt.handle(TouchTap(220, 163))  # inside modal-confirm [164,143,124,40]
    assert result == [True]
    assert rt.modal is None
    assert rt.fb.full_blits == full_before + 1  # underlying screen repainted


def test_tap_cancel_fires_false() -> None:
    rt = _runtime()
    result: list[bool] = []
    rt.open_modal(modal.Modal("Reboot", "Reboot?"), result.append)
    rt.handle(TouchTap(90, 163))  # inside modal-cancel [32,143,124,40]
    assert result == [False] and rt.modal is None


def test_enter_confirms_esc_cancels() -> None:
    rt = _runtime()
    got: list[bool] = []
    rt.open_modal(modal.Modal("t", "m"), got.append)
    rt.handle(ButtonPress("enter"))
    rt.open_modal(modal.Modal("t", "m"), got.append)
    rt.handle(ButtonPress("esc"))
    assert got == [True, False]


def test_modal_swallows_taps_on_the_underlying_screen() -> None:
    # A tap outside the modal must not reach the screen beneath it.
    rt = _runtime()
    rt.open_modal(modal.Modal("t", "m"), lambda ok: None)
    rt.handle(TouchTap(5, 5))  # far outside the modal box
    assert rt.modal is not None and rt.screen.id == "menu"  # still open, no nav


def test_ticks_frozen_while_modal_open() -> None:
    rt = _runtime()
    rt.open_modal(modal.Modal("t", "m"), lambda ok: None)
    before = len(rt.fb.rect_blits)
    rt.tick()  # must be a no-op while the dialog owns the screen
    assert len(rt.fb.rect_blits) == before


def test_pow_action_opens_confirm_modal() -> None:
    rt = _runtime()
    rt.dispatch("pow:poweroff")
    assert rt.modal is not None
    title = next(r for r in rt.modal.regions if r.id == "modal-title")
    assert title.text["value"] == "Power Off"
