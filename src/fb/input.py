# CyberDeck framebuffer HMI — evdev input (touch taps + deck buttons)

"""Reads the deck's input devices and yields unified HMI events.

Two evdev sources, both selected **by name** (event indices vary across boots):

- ``ADS7846 Touchscreen`` — the resistive panel. Raw ADC samples are mapped to
  panel pixels with the **same calibration model** as
  ``deploy/cyberdeck_touchd.py`` (same ``/etc/cyberdeck/touch-cal.json``:
  swap/invert/min/max, file merged over defaults, path overridable). A press
  latches the calibrated touch-down position; releasing emits a single
  :class:`TouchTap` there. No gestures — the runtime only needs taps.
- ``a7s-deck-buttons`` — the uinput device from ``deck-input.service``
  emitting KEY_UP/KEY_DOWN/KEY_ENTER/KEY_ESC → :class:`ButtonPress`.

Either device may be absent (degraded touch-only / buttons-only operation).
``evdev`` itself is only imported when real devices are opened, so this module
imports (and unit-tests) fine in a venv without it — tests inject fake device
objects exposing ``name``/``fd``/``read()``.

:func:`hit_test` is the pure companion: which touch-actionable region of a
resolved :class:`~src.fb.models.ScreenDef` is under a tap.
"""

from __future__ import annotations

import contextlib
import json
import selectors
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from src.fb.models import RegionDef, ScreenDef

TOUCH_NAME = "ADS7846 Touchscreen"
BUTTONS_NAME = "a7s-deck-buttons"

# Same file + defaults as deploy/cyberdeck_touchd.py (gesture keys omitted —
# they tune the pty bridge's swipe/long-press logic, not the corner mapping).
DEFAULT_CAL = "/etc/cyberdeck/touch-cal.json"
DEFAULT_CAL_DATA = {
    "swap_xy": True,  # ADS7846 is commonly rotated 90° vs the panel
    "invert_x": False,
    "invert_y": True,
    "x_min": 200,
    "x_max": 3900,
    "y_min": 200,
    "y_max": 3900,
}

PANEL_SIZE = (320, 240)

# Linux input constants (stable kernel ABI) so no evdev import is needed here.
EV_SYN = 0x00
EV_KEY = 0x01
EV_ABS = 0x03
SYN_REPORT = 0x00
ABS_X = 0x00
ABS_Y = 0x01
BTN_TOUCH = 0x14A
KEY_ESC = 1
KEY_ENTER = 28
KEY_UP = 103
KEY_DOWN = 108

_KEYMAP = {KEY_UP: "up", KEY_DOWN: "down", KEY_ENTER: "enter", KEY_ESC: "esc"}


@dataclass(frozen=True)
class TouchTap:
    """A finger tap at a calibrated panel pixel."""

    x: int
    y: int


@dataclass(frozen=True)
class ButtonPress:
    """A deck button press: ``up`` / ``down`` / ``enter`` / ``esc``."""

    key: str


Event = TouchTap | ButtonPress


class Device(Protocol):
    """The slice of ``evdev.InputDevice`` the reader uses (fakeable in tests)."""

    name: str
    fd: int

    def read(self) -> Any: ...  # iterable of events with .type/.code/.value
    def close(self) -> None: ...


# ── calibration (mirrors deploy/cyberdeck_touchd.py load_cal/raw_to_cell) ────


def load_cal(path: str = DEFAULT_CAL) -> dict:
    """Load the touch calibration file, merged over defaults (daemon semantics)."""
    try:
        with open(path) as fh:
            data = json.load(fh)
        return {**DEFAULT_CAL_DATA, **data}
    except (OSError, ValueError):
        return dict(DEFAULT_CAL_DATA)


def raw_to_pixel(rx: int, ry: int, cal: dict, width: int, height: int) -> tuple[int, int]:
    """Map a raw ADC sample to a 0-based panel pixel.

    Same math as the daemon's ``raw_to_cell`` — swap, normalise over the
    clamped span, clamp to 0..1, invert — but scaled to pixels instead of
    1-based terminal cells.
    """
    if cal["swap_xy"]:
        rx, ry = ry, rx
    xspan = max(1, cal["x_max"] - cal["x_min"])
    yspan = max(1, cal["y_max"] - cal["y_min"])
    nx = (rx - cal["x_min"]) / xspan
    ny = (ry - cal["y_min"]) / yspan
    nx = min(1.0, max(0.0, nx))
    ny = min(1.0, max(0.0, ny))
    if cal["invert_x"]:
        nx = 1.0 - nx
    if cal["invert_y"]:
        ny = 1.0 - ny
    return int(round(nx * (width - 1))), int(round(ny * (height - 1)))


# ── device discovery ─────────────────────────────────────────────────────────


def open_devices(
    touch_name: str = TOUCH_NAME,
    buttons_name: str = BUTTONS_NAME,
    devices: list[Any] | None = None,
) -> tuple[Any | None, Any | None]:
    """Pick the (touch, buttons) devices by exact name; either may be ``None``.

    ``devices`` injects an already-open device list for tests; by default the
    system's evdev devices are enumerated (requires python-evdev, deck only).
    Unmatched devices we opened ourselves are closed again.
    """
    opened_here = devices is None
    if devices is None:
        devices = _enumerate_evdev()
    touch = buttons = None
    for dev in devices:
        if touch is None and dev.name == touch_name:
            touch = dev
        elif buttons is None and dev.name == buttons_name:
            buttons = dev
        elif opened_here:
            with contextlib.suppress(OSError):
                dev.close()
    return touch, buttons


def _enumerate_evdev() -> list[Any]:
    """Open every evdev device (lazy import — evdev exists only on the deck)."""
    try:
        from evdev import InputDevice, list_devices
    except ImportError as exc:  # pragma: no cover - dev venv has no evdev
        raise RuntimeError("python-evdev is required to open real input devices") from exc
    out: list[Any] = []
    for path in sorted(list_devices()):
        with contextlib.suppress(OSError):
            out.append(InputDevice(path))
    return out


# ── the reader ────────────────────────────────────────────────────────────────


class InputReader:
    """Polls the touch + button devices and yields :data:`Event` objects.

    ``poll(timeout)`` is non-blocking-friendly: it waits at most ``timeout``
    seconds (0 = return immediately) so the runtime can interleave ticks such
    as ``fb.unblank()``. Construct with already-open devices, or use
    :meth:`open` to discover them by name on the deck.
    """

    def __init__(
        self,
        touch: Device | None = None,
        buttons: Device | None = None,
        *,
        cal: dict | None = None,
        cal_path: str = DEFAULT_CAL,
        size: tuple[int, int] = PANEL_SIZE,
    ) -> None:
        self.touch = touch
        self.buttons = buttons
        self.cal = cal if cal is not None else load_cal(cal_path)
        self.width, self.height = size
        self._sel = selectors.DefaultSelector()
        if touch is not None:
            self._sel.register(touch.fd, selectors.EVENT_READ, data=touch)
        if buttons is not None:
            self._sel.register(buttons.fd, selectors.EVENT_READ, data=buttons)
        # touch state (mirrors the daemon's press/release latch, minus gestures)
        self._rx = 0
        self._ry = 0
        self._pressed = False
        self._down: tuple[int, int] | None = None

    @classmethod
    def open(
        cls,
        *,
        cal_path: str = DEFAULT_CAL,
        size: tuple[int, int] = PANEL_SIZE,
    ) -> InputReader:
        """Discover the deck's devices by name and build a reader."""
        touch, buttons = open_devices()
        return cls(touch, buttons, cal_path=cal_path, size=size)

    @property
    def has_touch(self) -> bool:
        return self.touch is not None

    @property
    def has_buttons(self) -> bool:
        return self.buttons is not None

    def poll(self, timeout: float | None = 0.0) -> list[Event]:
        """Return the events that arrived within ``timeout`` seconds (may be [])."""
        if self.touch is None and self.buttons is None:
            return []
        out: list[Event] = []
        for key, _mask in self._sel.select(timeout):
            dev = key.data
            try:
                events = list(dev.read())
            except OSError:
                events = []
            if dev is self.touch:
                out.extend(self._touch_events(events))
            else:
                out.extend(self._button_events(events))
        return out

    def close(self) -> None:
        """Release the selector and both devices."""
        self._sel.close()
        for dev in (self.touch, self.buttons):
            if dev is not None:
                with contextlib.suppress(OSError):
                    dev.close()

    def _touch_events(self, events: list[Any]) -> list[TouchTap]:
        """Tap on release, at the calibrated touch-down position (daemon-style)."""
        taps: list[TouchTap] = []
        for ev in events:
            if ev.type == EV_ABS:
                if ev.code == ABS_X:
                    self._rx = ev.value
                elif ev.code == ABS_Y:
                    self._ry = ev.value
            elif ev.type == EV_KEY and ev.code == BTN_TOUCH:
                self._pressed = ev.value == 1
            elif ev.type == EV_SYN and ev.code == SYN_REPORT:
                if self._pressed and self._down is None:
                    self._down = raw_to_pixel(self._rx, self._ry, self.cal, self.width, self.height)
                elif not self._pressed and self._down is not None:
                    taps.append(TouchTap(*self._down))
                    self._down = None
        return taps

    def _button_events(self, events: list[Any]) -> list[ButtonPress]:
        """Key-down (value 1) of a mapped code → :class:`ButtonPress`."""
        return [
            ButtonPress(_KEYMAP[ev.code])
            for ev in events
            if ev.type == EV_KEY and ev.value == 1 and ev.code in _KEYMAP
        ]


# ── hit testing ───────────────────────────────────────────────────────────────


def hit_test(screen: ScreenDef, x: int, y: int) -> RegionDef | None:
    """Topmost touch-actionable region containing (x, y), or ``None``.

    Topmost = highest ``z``; ties break to the later region in YAML order.
    Regions without a ``touch`` action (or an unresolved rect) never match.
    Containment is half-open: ``x0 <= x < x0 + w``, likewise for y.
    """
    best: RegionDef | None = None
    best_key: tuple[int, int] | None = None
    for index, region in enumerate(screen.regions):
        if region.touch is None or region.rect is None:
            continue
        rx, ry, rw, rh = region.rect
        if not (rx <= x < rx + rw and ry <= y < ry + rh):
            continue
        key = (region.z, index)
        if best_key is None or key > best_key:
            best, best_key = region, key
    return best
