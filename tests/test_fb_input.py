# Tests — fb HMI input: calibration, tap/button events, device pick, hit_test

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import NamedTuple

from src.fb.input import (
    ABS_X,
    ABS_Y,
    BTN_LEFT,
    BTN_TOUCH,
    BUTTONS_NAME,
    DEFAULT_CAL_DATA,
    EV_ABS,
    EV_KEY,
    EV_REL,
    EV_SYN,
    KEY_A,
    KEY_DOWN,
    KEY_ENTER,
    KEY_ESC,
    KEY_F1,
    KEY_F3,
    KEY_LEFTCTRL,
    KEY_LEFTSHIFT,
    KEY_SPACE,
    KEY_UP,
    REL_WHEEL,
    REL_X,
    REL_Y,
    SYN_REPORT,
    TOUCH_NAME,
    Back,
    InputReader,
    Key,
    Nav,
    Pointer,
    Scroll,
    Select,
    Soft,
    TouchTap,
    classify,
    hit_test,
    key_to_bytes,
    load_cal,
    open_devices,
    raw_to_pixel,
)
from src.fb.models import ScreenDef


class Ev(NamedTuple):
    """A fake evdev event (matches the .type/.code/.value shape)."""

    type: int
    code: int
    value: int


class FakeDevice:
    """Fake evdev device with a real (pipe-backed) fd so selectors work."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._r, self._w = os.pipe()
        self.fd = self._r
        self._queue: list[Ev] = []
        self.closed = False

    def push(self, *events: Ev) -> None:
        self._queue.extend(events)
        os.write(self._w, b"x")

    def read(self):
        os.read(self.fd, 4096)
        events, self._queue = self._queue, []
        return iter(events)

    def close(self) -> None:
        if not self.closed:
            os.close(self._r)
            os.close(self._w)
            self.closed = True


IDENT_CAL = {
    "swap_xy": False,
    "invert_x": False,
    "invert_y": False,
    "x_min": 0,
    "x_max": 1000,
    "y_min": 0,
    "y_max": 1000,
}


def tap_events(rx: int, ry: int) -> list[Ev]:
    return [
        Ev(EV_ABS, ABS_X, rx),
        Ev(EV_ABS, ABS_Y, ry),
        Ev(EV_KEY, BTN_TOUCH, 1),
        Ev(EV_SYN, SYN_REPORT, 0),
        Ev(EV_KEY, BTN_TOUCH, 0),
        Ev(EV_SYN, SYN_REPORT, 0),
    ]


# --- calibration file (daemon semantics) ------------------------------------


def test_load_cal_missing_file_yields_defaults(tmp_path: Path) -> None:
    assert load_cal(str(tmp_path / "nope.json")) == DEFAULT_CAL_DATA


def test_load_cal_corrupt_file_yields_defaults(tmp_path: Path) -> None:
    f = tmp_path / "touch-cal.json"
    f.write_text("{not json", encoding="utf-8")
    assert load_cal(str(f)) == DEFAULT_CAL_DATA


def test_load_cal_merges_over_defaults(tmp_path: Path) -> None:
    f = tmp_path / "touch-cal.json"
    f.write_text(json.dumps({"x_min": 500, "invert_x": True}), encoding="utf-8")
    cal = load_cal(str(f))
    assert cal["x_min"] == 500 and cal["invert_x"] is True
    assert cal["swap_xy"] is True  # default preserved
    assert cal["y_max"] == 3900


# --- raw -> pixel math (mirrors cyberdeck_touchd.raw_to_cell) ----------------


def test_default_cal_corners_map_to_panel_corners() -> None:
    # Daemon defaults: swap_xy=True, invert_y=True, range 200..3900.
    cal = dict(DEFAULT_CAL_DATA)
    assert raw_to_pixel(200, 200, cal, 320, 240) == (0, 239)
    assert raw_to_pixel(3900, 3900, cal, 320, 240) == (319, 0)
    assert raw_to_pixel(2050, 2050, cal, 320, 240) == (160, 120)


def test_raw_values_clamp_to_calibrated_range() -> None:
    cal = dict(DEFAULT_CAL_DATA)
    assert raw_to_pixel(0, 0, cal, 320, 240) == (0, 239)
    assert raw_to_pixel(4095, 4095, cal, 320, 240) == (319, 0)


def test_swap_xy_routes_raw_y_to_pixel_x() -> None:
    cal = {**IDENT_CAL, "swap_xy": True}
    x, y = raw_to_pixel(250, 750, cal, 320, 240)
    assert (x, y) == (239, 60)  # 0.75 -> x, 0.25 -> y


def test_invert_axes() -> None:
    assert raw_to_pixel(250, 0, {**IDENT_CAL, "invert_x": True}, 320, 240) == (239, 0)
    assert raw_to_pixel(0, 250, {**IDENT_CAL, "invert_y": True}, 320, 240) == (0, 179)


def test_degenerate_span_does_not_divide_by_zero() -> None:
    cal = {**IDENT_CAL, "x_min": 100, "x_max": 100}
    x, _ = raw_to_pixel(100, 0, cal, 320, 240)
    assert 0 <= x <= 319


def test_affine_calibration_corrects_cross_axis_skew() -> None:
    cal = {
        **IDENT_CAL,
        "affine": [0.14, 0.05, -230.0, -0.002, 0.11, -85.0],
    }
    assert raw_to_pixel(1600, 2800, cal, 320, 240) == (134, 220)


def test_invalid_affine_falls_back_to_axis_mapping() -> None:
    cal = {**IDENT_CAL, "affine": ["bad", 0, 0, 0, 1, 0]}
    assert raw_to_pixel(500, 500, cal, 320, 240) == (160, 120)


# --- touch taps ---------------------------------------------------------------


def touch_reader(dev: FakeDevice) -> InputReader:
    return InputReader(touch=dev, cal=dict(IDENT_CAL))


def test_tap_emitted_on_release_at_calibrated_coords() -> None:
    dev = FakeDevice(TOUCH_NAME)
    reader = touch_reader(dev)
    dev.push(*tap_events(500, 500))
    assert reader.poll(0) == [TouchTap(160, 120)]
    reader.close()


def test_no_tap_while_finger_still_down() -> None:
    dev = FakeDevice(TOUCH_NAME)
    reader = touch_reader(dev)
    dev.push(
        Ev(EV_ABS, ABS_X, 500),
        Ev(EV_ABS, ABS_Y, 500),
        Ev(EV_KEY, BTN_TOUCH, 1),
        Ev(EV_SYN, SYN_REPORT, 0),
    )
    assert reader.poll(0) == []
    dev.push(Ev(EV_KEY, BTN_TOUCH, 0), Ev(EV_SYN, SYN_REPORT, 0))
    assert reader.poll(0) == [TouchTap(160, 120)]
    reader.close()


def test_tap_uses_median_position_to_reject_noisy_touch_down() -> None:
    dev = FakeDevice(TOUCH_NAME)
    reader = touch_reader(dev)
    dev.push(
        Ev(EV_ABS, ABS_X, 0),
        Ev(EV_ABS, ABS_Y, 0),
        Ev(EV_KEY, BTN_TOUCH, 1),
        Ev(EV_SYN, SYN_REPORT, 0),
        # The first report is a displaced contact transient.  Two stable
        # reports must win instead of sending the tap to a neighbouring key.
        Ev(EV_ABS, ABS_X, 1000),
        Ev(EV_ABS, ABS_Y, 1000),
        Ev(EV_SYN, SYN_REPORT, 0),
        Ev(EV_ABS, ABS_X, 1000),
        Ev(EV_ABS, ABS_Y, 1000),
        Ev(EV_SYN, SYN_REPORT, 0),
        Ev(EV_KEY, BTN_TOUCH, 0),
        Ev(EV_SYN, SYN_REPORT, 0),
    )
    assert reader.poll(0) == [TouchTap(319, 239, raw=(1000, 1000))]
    reader.close()


def test_two_taps_in_one_poll() -> None:
    dev = FakeDevice(TOUCH_NAME)
    reader = touch_reader(dev)
    dev.push(*tap_events(0, 0), *tap_events(1000, 1000))
    assert reader.poll(0) == [TouchTap(0, 0), TouchTap(319, 239)]
    reader.close()


# --- controller intents --------------------------------------------------------


def test_controller_keycodes_map_to_intents() -> None:
    dev = FakeDevice(BUTTONS_NAME)
    reader = InputReader(controller=dev)
    dev.push(
        Ev(EV_KEY, KEY_UP, 1),
        Ev(EV_SYN, SYN_REPORT, 0),
        Ev(EV_KEY, KEY_DOWN, 1),
        Ev(EV_KEY, KEY_ENTER, 1),
        Ev(EV_KEY, KEY_ESC, 1),
        Ev(EV_KEY, KEY_F1, 1),
        Ev(EV_KEY, KEY_F3, 1),
        Ev(EV_SYN, SYN_REPORT, 0),
    )
    assert reader.poll(0) == [
        Nav("up"),
        Nav("down"),
        Select(),
        Back(),
        Soft(0),
        Soft(2),
    ]
    reader.close()


def test_controller_release_repeat_and_unknown_codes_ignored() -> None:
    dev = FakeDevice(BUTTONS_NAME)
    reader = InputReader(controller=dev)
    dev.push(
        Ev(EV_KEY, KEY_UP, 0),  # release
        Ev(EV_KEY, KEY_UP, 2),  # autorepeat
        Ev(EV_KEY, 200, 1),  # unmapped code
        Ev(EV_SYN, SYN_REPORT, 0),
    )
    assert reader.poll(0) == []
    reader.close()


def test_controller_custom_keymap() -> None:
    dev = FakeDevice(BUTTONS_NAME)
    reader = InputReader(controller=dev, keymap={KEY_ENTER: ("back",)})
    dev.push(Ev(EV_KEY, KEY_ENTER, 1))
    assert reader.poll(0) == [Back()]
    reader.close()


# --- keyboard ------------------------------------------------------------------


def test_keyboard_printable_and_shift() -> None:
    dev = FakeDevice("USB Keyboard")
    reader = InputReader(keyboards=[dev])
    dev.push(
        Ev(EV_KEY, KEY_A, 1),  # 'a'
        Ev(EV_KEY, KEY_LEFTSHIFT, 1),
        Ev(EV_KEY, KEY_A, 1),  # 'A'
        Ev(EV_KEY, KEY_LEFTSHIFT, 0),
        Ev(EV_KEY, KEY_SPACE, 1),  # ' '
    )
    out = reader.poll(0)
    assert out == [Key("a", "a"), Key("a", "A", shift=True), Key("space", " ")]
    reader.close()


def test_keyboard_named_and_ctrl() -> None:
    dev = FakeDevice("USB Keyboard")
    reader = InputReader(keyboards=[dev])
    dev.push(
        Ev(EV_KEY, KEY_ENTER, 1),
        Ev(EV_KEY, KEY_UP, 1),
        Ev(EV_KEY, KEY_LEFTCTRL, 1),
        Ev(EV_KEY, KEY_A, 1),  # ctrl held
    )
    out = reader.poll(0)
    assert out == [Key("enter", ""), Key("up", ""), Key("a", "a", ctrl=True)]
    reader.close()


def test_keyboard_autorepeat_kept_release_ignored() -> None:
    dev = FakeDevice("USB Keyboard")
    reader = InputReader(keyboards=[dev])
    dev.push(
        Ev(EV_KEY, KEY_A, 2),  # autorepeat → kept
        Ev(EV_KEY, KEY_A, 0),  # release → ignored
    )
    assert reader.poll(0) == [Key("a", "a")]
    reader.close()


def test_key_to_bytes() -> None:
    assert key_to_bytes(Key("a", "a")) == b"a"
    assert key_to_bytes(Key("a", "A", shift=True)) == b"A"
    assert key_to_bytes(Key("enter", "")) == b"\r"
    assert key_to_bytes(Key("esc", "")) == b"\x1b"
    assert key_to_bytes(Key("up", "")) == b"\x1b[A"
    assert key_to_bytes(Key("backspace", "")) == b"\x7f"
    assert key_to_bytes(Key("c", "c", ctrl=True)) == b"\x03"  # Ctrl-C
    assert key_to_bytes(Key("a", "a", alt=True)) == b"\x1ba"


# --- pointer (joystick-as-mouse / real mouse) ----------------------------------


def test_pointer_nav_emits_one_step_per_flick(monkeypatch) -> None:
    """One nudge = one step, however much travel arrives in a single poll.

    The old behaviour drained the accumulator in a loop, so a poll carrying
    2.5 nav_steps emitted two Navs and the selection jumped two rows.
    """
    import src.fb.input as fb_input

    now = [1000.0]
    monkeypatch.setattr(fb_input.time, "monotonic", lambda: now[0])

    dev = FakeDevice("cyberdeck-pointer")
    reader = InputReader(pointers=[dev], nav_step=10)

    dev.push(Ev(EV_REL, REL_X, 25), Ev(EV_SYN, SYN_REPORT, 0))  # 2.5 steps of travel
    assert reader.poll(0) == [Nav("right")]  # still only ONE step

    # held, but inside the repeat delay → nothing yet
    now[0] += 0.1
    dev.push(Ev(EV_REL, REL_X, 25), Ev(EV_SYN, SYN_REPORT, 0))
    assert reader.poll(0) == []

    # past the repeat delay → exactly one more
    now[0] += fb_input.NAV_REPEAT_DELAY
    dev.push(Ev(EV_REL, REL_X, 25), Ev(EV_SYN, SYN_REPORT, 0))
    assert reader.poll(0) == [Nav("right")]

    # stick released: idle longer than the reset window clears the accumulator,
    # so leftover travel cannot stack into a surprise jump later
    now[0] += fb_input.NAV_IDLE_RESET + 0.1
    assert reader.poll(0) == []
    dev.push(Ev(EV_REL, REL_Y, -12), Ev(EV_SYN, SYN_REPORT, 0))  # fresh flick up
    assert reader.poll(0) == [Nav("up")]
    reader.close()


def test_pointer_mode_emits_pointer_and_wheel_scrolls() -> None:
    dev = FakeDevice("cyberdeck-pointer")
    reader = InputReader(pointers=[dev], pointer_mode=True)
    dev.push(Ev(EV_REL, REL_X, 5), Ev(EV_REL, REL_Y, -3), Ev(EV_REL, REL_WHEEL, 1))
    assert reader.poll(0) == [Scroll(1), Pointer(5, -3)]
    reader.close()


def test_pointer_click_is_select() -> None:
    dev = FakeDevice("cyberdeck-pointer")
    reader = InputReader(pointers=[dev])
    dev.push(Ev(EV_KEY, BTN_LEFT, 1))
    assert reader.poll(0) == [Select()]
    reader.close()


# --- classification ------------------------------------------------------------


class CapDevice(FakeDevice):
    def __init__(self, name: str, caps: dict) -> None:
        super().__init__(name)
        self._caps = caps

    def capabilities(self) -> dict:
        return self._caps


def test_classify_by_name_and_capability() -> None:
    assert classify(CapDevice(BUTTONS_NAME, {})) == "controller"
    assert classify(CapDevice("ADS7846", {EV_ABS: [ABS_X], EV_KEY: [BTN_TOUCH]})) == "touch"
    assert classify(CapDevice("Logitech Mouse", {EV_REL: [REL_X]})) == "pointer"
    assert classify(CapDevice("USB Keyboard", {EV_KEY: [KEY_A, KEY_ENTER]})) == "keyboard"
    assert classify(CapDevice("axp-pek", {EV_KEY: [116]})) is None  # a lone power key


# --- device selection + degradation ---------------------------------------------


def test_open_devices_picks_by_name() -> None:
    other = FakeDevice("gpio-keys")
    touch = FakeDevice(TOUCH_NAME)
    buttons = FakeDevice(BUTTONS_NAME)
    t, b = open_devices(devices=[other, touch, buttons])
    assert t is touch and b is buttons
    assert not other.closed  # injected devices are never closed by the picker
    for d in (other, touch, buttons):
        d.close()


def test_open_devices_tolerates_absent_devices() -> None:
    buttons = FakeDevice(BUTTONS_NAME)
    assert open_devices(devices=[buttons]) == (None, buttons)
    assert open_devices(devices=[]) == (None, None)
    buttons.close()


def test_controller_only_reader_works() -> None:
    dev = FakeDevice(BUTTONS_NAME)
    reader = InputReader(controller=dev)
    assert not reader.has_touch and reader.has_buttons
    dev.push(Ev(EV_KEY, KEY_ENTER, 1))
    assert reader.poll(0) == [Select()]
    reader.close()


def test_touch_only_reader_works() -> None:
    dev = FakeDevice(TOUCH_NAME)
    reader = touch_reader(dev)
    assert reader.has_touch and not reader.has_buttons
    dev.push(*tap_events(500, 500))
    assert reader.poll(0) == [TouchTap(160, 120)]
    reader.close()


def test_rescan_adds_a_hotplugged_keyboard() -> None:
    reader = InputReader()  # nothing connected yet
    assert not reader.has_keyboard
    kbd = CapDevice("M7 Keyboard", {EV_KEY: [KEY_A, KEY_ENTER]})
    added = reader.rescan([kbd])  # BT keyboard appears
    assert added == 1 and reader.has_keyboard
    kbd.push(Ev(EV_KEY, KEY_A, 1))
    assert reader.poll(0) == [Key("a", "a")]
    reader.rescan([kbd])  # already registered → not added twice
    reader.close()


def test_rescan_ignores_irrelevant_devices() -> None:
    reader = InputReader()
    power = CapDevice("axp-pek", {EV_KEY: [116]})
    assert reader.rescan([power]) == 0
    reader.close()


def test_poll_drops_a_disconnected_device() -> None:
    class Dropping(CapDevice):
        def read(self):  # simulate a device that vanished
            raise OSError("device gone")

    reader = InputReader()
    kbd = Dropping("M7 Keyboard", {EV_KEY: [KEY_A]})
    reader.rescan([kbd])
    assert reader.has_keyboard
    kbd.push(Ev(EV_KEY, KEY_A, 1))  # make the fd 'ready' so poll reads it
    reader.poll(0)  # read raises OSError → device unregistered
    assert not reader.has_keyboard
    reader.close()


def test_no_devices_polls_empty() -> None:
    reader = InputReader()
    assert reader.poll(0) == []
    assert reader.poll(None) == []  # must not block forever with nothing registered
    reader.close()


def test_poll_with_nothing_pending_returns_empty() -> None:
    dev = FakeDevice(BUTTONS_NAME)
    reader = InputReader(controller=dev)
    assert reader.poll(0) == []
    reader.close()


def test_reader_reads_cal_file(tmp_path: Path) -> None:
    f = tmp_path / "touch-cal.json"
    f.write_text(json.dumps(IDENT_CAL), encoding="utf-8")
    dev = FakeDevice(TOUCH_NAME)
    reader = InputReader(touch=dev, cal_path=str(f))
    dev.push(*tap_events(500, 500))
    assert reader.poll(0) == [TouchTap(160, 120)]
    reader.close()


# --- hit_test --------------------------------------------------------------------


def make_screen(*regions: dict) -> ScreenDef:
    return ScreenDef.model_validate({"id": "s", "regions": list(regions)}).resolve()


def test_hit_test_finds_touch_region() -> None:
    s = make_screen(
        {"id": "a", "rect": [0, 0, 100, 100], "touch": {"action": "screen:a"}},
    )
    hit = hit_test(s, 50, 50)
    assert hit is not None and hit.id == "a"


def test_hit_test_ignores_regions_without_touch() -> None:
    s = make_screen(
        {"id": "deco", "rect": [0, 0, 100, 100], "z": 99},
        {"id": "btn", "rect": [0, 0, 100, 100], "touch": {"action": "x"}},
    )
    hit = hit_test(s, 10, 10)
    assert hit is not None and hit.id == "btn"


def test_hit_test_highest_z_wins() -> None:
    s = make_screen(
        {"id": "under", "rect": [0, 0, 100, 100], "z": 0, "touch": {"action": "u"}},
        {"id": "over", "rect": [0, 0, 100, 100], "z": 5, "touch": {"action": "o"}},
        {"id": "later-but-lower", "rect": [0, 0, 100, 100], "z": 1, "touch": {"action": "l"}},
    )
    hit = hit_test(s, 1, 1)
    assert hit is not None and hit.id == "over"


def test_hit_test_z_tie_breaks_to_later_region() -> None:
    s = make_screen(
        {"id": "first", "rect": [0, 0, 100, 100], "touch": {"action": "f"}},
        {"id": "second", "rect": [0, 0, 100, 100], "touch": {"action": "s"}},
    )
    hit = hit_test(s, 1, 1)
    assert hit is not None and hit.id == "second"


def test_hit_test_miss_returns_none() -> None:
    s = make_screen({"id": "a", "rect": [10, 10, 20, 20], "touch": {"action": "x"}})
    assert hit_test(s, 0, 0) is None
    assert hit_test(s, 200, 200) is None


def test_hit_test_containment_is_half_open() -> None:
    s = make_screen({"id": "a", "rect": [10, 10, 20, 20], "touch": {"action": "x"}})
    assert hit_test(s, 10, 10) is not None  # top-left inclusive
    assert hit_test(s, 29, 29) is not None  # last pixel inside
    assert hit_test(s, 30, 30) is None  # bottom-right exclusive


def test_hit_test_anchored_region_after_resolve() -> None:
    s = make_screen(
        {"id": "bar", "rect": [0, 0, 320, 20]},
        {
            "id": "body",
            "anchor": {"below": "bar", "left": 0, "w": 320, "h": 220},
            "touch": {"action": "screen:body"},
        },
    )
    hit = hit_test(s, 160, 120)
    assert hit is not None and hit.id == "body"
    assert hit_test(s, 160, 5) is None  # statusbar has no touch action
