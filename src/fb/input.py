# CyberDeck framebuffer HMI — unified input (touch + controller + keyboard + pointer)

"""Read the deck's input devices and yield **semantic intents**, not keycodes.

The deck's controls reach Linux as ordinary evdev devices (see
``docs/fb-input.md``): the resistive **touchscreen**, the **controller** (the
RP2040 buttons/encoder/joystick, via the UART→uinput daemon), a real
**keyboard** (USB/BT, interchangeable with the controller's typing keys), and a
**pointer** (the joystick presented as a mouse, or a real mouse). This module
classifies each device by role and turns its raw events into intents the HMI
consumes regardless of which hardware produced them:

- :class:`TouchTap` — a calibrated finger tap.
- :class:`Nav` — directional navigation (``up``/``down``/``left``/``right``),
  from the controller d-pad or the pointer thresholded in *nav* mode.
- :class:`Select` / :class:`Back` — activate / go-back (controller A / B).
- :class:`Soft` — one of the context soft-keys (index 0–3).
- :class:`Scroll` — an encoder/wheel detent.
- :class:`Key` — a keyboard key (text or a named special), for the terminal and
  text entry. :func:`key_to_bytes` turns one into PTY bytes.
- :class:`Pointer` — relative motion, when a screen opts into *pointer* mode.

The controller emits high-level intents (it's dedicated navigation); a keyboard
emits :class:`Key` and the runtime decides meaning by context (menu vs
terminal). Which physical keycode maps to which controller intent is data
(:data:`DEFAULT_CONTROLLER_MAP`), so the daemon/firmware can change without
touching this file.

``evdev`` is imported only when real devices are opened, so this module imports
(and unit-tests) fine in a venv without it — tests inject fake device objects
exposing ``name``/``fd``/``read()`` (and ``capabilities()`` for classification).

:func:`hit_test` is the pure companion: which touch-actionable region of a
resolved :class:`~src.fb.models.ScreenDef` is under a tap.
"""

from __future__ import annotations

import contextlib
import json
import selectors
import time
from dataclasses import dataclass, field
from statistics import median
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from src.fb.models import RegionDef, ScreenDef

TOUCH_NAME = "ADS7846 Touchscreen"
BUTTONS_NAME = "a7s-deck-buttons"  # the controller uinput device (deck-input daemon)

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
EV_REL = 0x02
EV_ABS = 0x03
SYN_REPORT = 0x00
ABS_X = 0x00
ABS_Y = 0x01
REL_X = 0x00
REL_Y = 0x01
REL_WHEEL = 0x08
BTN_TOUCH = 0x14A
BTN_LEFT = 0x110

# Keyboard/nav keycodes used by the controller map + text decoder.
KEY_ESC = 1
KEY_BACKSPACE = 14
KEY_TAB = 15
KEY_ENTER = 28
KEY_LEFTCTRL = 29
KEY_LEFTSHIFT = 42
KEY_RIGHTSHIFT = 54
KEY_LEFTALT = 56
KEY_SPACE = 57
KEY_F1 = 59
KEY_F2 = 60
KEY_F3 = 61
KEY_F4 = 62
KEY_HOME = 102
KEY_UP = 103
KEY_PAGEUP = 104
KEY_LEFT = 105
KEY_RIGHT = 106
KEY_END = 107
KEY_DOWN = 108
KEY_PAGEDOWN = 109
KEY_INSERT = 110
KEY_DELETE = 111
KEY_KPENTER = 96
KEY_RIGHTCTRL = 97
KEY_RIGHTALT = 100
KEY_A = 30  # start of the home row; used only as a keyboard-capability probe


# ── intents ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class TouchTap:
    """A finger tap at a calibrated panel pixel.

    ``raw`` is the uncalibrated ADC sample the tap came from, carried so the
    calibration screen can fit a new mapping from inside the running HMI instead
    of a separate process seizing /dev/fb0. None for synthetic taps in tests.
    """

    x: int
    y: int
    # compare=False: raw is provenance, not identity. Every consumer cares where
    # the tap landed, and tests construct expected taps by position.
    raw: tuple[int, int] | None = field(default=None, compare=False)


@dataclass(frozen=True)
class Nav:
    """Directional navigation: ``up`` / ``down`` / ``left`` / ``right``."""

    direction: str


@dataclass(frozen=True)
class Select:
    """Activate the focused item (controller A / keyboard Enter)."""


@dataclass(frozen=True)
class Back:
    """Go back / cancel (controller B / keyboard Esc)."""


@dataclass(frozen=True)
class Soft:
    """A context soft-key press, indexed 0–3 (the buttons under the screen)."""

    index: int


@dataclass(frozen=True)
class Scroll:
    """An encoder/wheel detent; ``delta`` is signed (+ up/away, − down/toward)."""

    delta: int


@dataclass(frozen=True)
class Key:
    """A keyboard key: ``text`` is the character(s) (``''`` for named specials).

    ``keysym`` is a stable name (``a``, ``space``, ``enter``, ``up``…). The
    modifier flags reflect held Shift/Ctrl/Alt. :func:`key_to_bytes` renders one
    to the bytes a PTY expects.
    """

    keysym: str
    text: str = ""
    ctrl: bool = False
    alt: bool = False
    shift: bool = False


@dataclass(frozen=True)
class Pointer:
    """Relative pointer motion (only emitted when a screen opts into pointer mode)."""

    dx: int
    dy: int


Event = TouchTap | Nav | Select | Back | Soft | Scroll | Key | Pointer


# ── controller keymap (data-driven; the daemon/firmware can change codes) ─────

# code -> intent spec: ("nav", dir) | ("select",) | ("back",) | ("soft", i) | ("scroll", delta)
DEFAULT_CONTROLLER_MAP: dict[int, tuple] = {
    KEY_UP: ("nav", "up"),
    KEY_DOWN: ("nav", "down"),
    KEY_LEFT: ("nav", "left"),
    KEY_RIGHT: ("nav", "right"),
    KEY_ENTER: ("select",),
    KEY_ESC: ("back",),
    KEY_F1: ("soft", 0),
    KEY_F2: ("soft", 1),
    KEY_F3: ("soft", 2),
    KEY_F4: ("soft", 3),
}


def _intent_from_spec(spec: tuple) -> Event | None:
    kind = spec[0]
    if kind == "nav":
        return Nav(spec[1])
    if kind == "select":
        return Select()
    if kind == "back":
        return Back()
    if kind == "soft":
        return Soft(int(spec[1]))
    if kind == "scroll":
        return Scroll(int(spec[1]))
    return None


# ── keyboard text decoding (US layout) ───────────────────────────────────────


def _row(start: int, base: str, shifted: str) -> dict[int, tuple[str, str]]:
    return {start + i: (base[i], shifted[i]) for i in range(len(base))}


# code -> (unshifted, shifted) printable character
_KEY_CHARS: dict[int, tuple[str, str]] = {
    **_row(2, "1234567890-=", "!@#$%^&*()_+"),  # number row (codes 2..13)
    **_row(16, "qwertyuiop[]", "QWERTYUIOP{}"),  # codes 16..27
    **_row(30, "asdfghjkl;'", 'ASDFGHJKL:"'),  # codes 30..40
    **_row(44, "zxcvbnm,./", "ZXCVBNM<>?"),  # codes 44..53
    41: ("`", "~"),
    43: ("\\", "|"),
    KEY_SPACE: (" ", " "),
}

# code -> keysym for named (non-text) keys
_KEY_NAMED: dict[int, str] = {
    KEY_ENTER: "enter",
    KEY_KPENTER: "enter",
    KEY_ESC: "esc",
    KEY_BACKSPACE: "backspace",
    KEY_TAB: "tab",
    KEY_UP: "up",
    KEY_DOWN: "down",
    KEY_LEFT: "left",
    KEY_RIGHT: "right",
    KEY_HOME: "home",
    KEY_END: "end",
    KEY_PAGEUP: "pageup",
    KEY_PAGEDOWN: "pagedown",
    KEY_DELETE: "delete",
    KEY_INSERT: "insert",
}

_MODIFIERS: dict[int, str] = {
    KEY_LEFTSHIFT: "shift",
    KEY_RIGHTSHIFT: "shift",
    KEY_LEFTCTRL: "ctrl",
    KEY_RIGHTCTRL: "ctrl",
    KEY_LEFTALT: "alt",
    KEY_RIGHTALT: "alt",
}

_NAMED_BYTES: dict[str, bytes] = {
    "enter": b"\r",
    "backspace": b"\x7f",
    "tab": b"\t",
    "esc": b"\x1b",
    "up": b"\x1b[A",
    "down": b"\x1b[B",
    "right": b"\x1b[C",
    "left": b"\x1b[D",
    "home": b"\x1b[H",
    "end": b"\x1b[F",
    "delete": b"\x1b[3~",
    "insert": b"\x1b[2~",
    "pageup": b"\x1b[5~",
    "pagedown": b"\x1b[6~",
    "space": b" ",
}


def key_to_bytes(key: Key) -> bytes:
    """The bytes a PTY expects for *key* (printables, control combos, specials)."""
    if key.keysym in _NAMED_BYTES and not key.text:
        return _NAMED_BYTES[key.keysym]
    text = key.text
    if not text:
        return b""
    if key.ctrl and len(text) == 1:
        # Ctrl-A..Ctrl-Z (and a few punctuation) → 0x01..0x1a etc.
        code = ord(text.upper()) & 0x1F
        return bytes([code])
    if key.alt:  # Alt/Meta prefixes ESC
        return b"\x1b" + text.encode("utf-8", "replace")
    return text.encode("utf-8", "replace")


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

    A six-value ``affine`` calibration takes precedence when present.  The
    legacy axis-aligned fields remain supported so existing decks do not need
    to recalibrate after upgrading.

    Same math as the daemon's ``raw_to_cell`` — swap, normalise over the
    clamped span, clamp to 0..1, invert — but scaled to pixels instead of
    1-based terminal cells.
    """
    affine = cal.get("affine")
    if isinstance(affine, list) and len(affine) == 6:
        try:
            a, b, c, d, e, f = (float(value) for value in affine)
        except (TypeError, ValueError):
            pass
        else:
            px = min(width - 1, max(0, int(round(a * rx + b * ry + c))))
            py = min(height - 1, max(0, int(round(d * rx + e * ry + f))))
            return px, py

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


# ── device discovery + classification ────────────────────────────────────────

TOUCH = "touch"
CONTROLLER = "controller"
KEYBOARD = "keyboard"
POINTER = "pointer"


def _capability_codes(dev: Any, ev_type: int) -> set[int]:
    """The codes a device advertises for *ev_type* (EV_ABS entries may be tuples)."""
    try:
        caps = dev.capabilities()
    except Exception:  # noqa: BLE001 — a device without capabilities() classifies as unknown
        return set()
    out: set[int] = set()
    for entry in caps.get(ev_type, []):
        out.add(entry[0] if isinstance(entry, tuple) else entry)
    return out


def classify(dev: Any, controller_name: str = BUTTONS_NAME) -> str | None:
    """Role for *dev*: ``touch`` / ``controller`` / ``keyboard`` / ``pointer``.

    The controller is matched by name (it's a known uinput device); everything
    else by capability. ``None`` for devices we don't drive (power buttons, ADCs).
    """
    if getattr(dev, "name", None) == controller_name:
        return CONTROLLER
    keys = _capability_codes(dev, EV_KEY)
    if BTN_TOUCH in keys and ABS_X in _capability_codes(dev, EV_ABS):
        return TOUCH
    if REL_X in _capability_codes(dev, EV_REL):
        return POINTER
    if KEY_A in keys or KEY_ENTER in keys:
        return KEYBOARD
    return None


def open_devices(
    touch_name: str = TOUCH_NAME,
    buttons_name: str = BUTTONS_NAME,
    devices: list[Any] | None = None,
) -> tuple[Any | None, Any | None]:
    """Pick the (touch, controller) devices by exact name; either may be ``None``.

    Kept for the touch-calibration tool. ``devices`` injects an already-open
    device list for tests; by default the system's evdev devices are enumerated.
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

NAV_STEP = 40  # accumulated pointer motion (px-ish) per Nav step in nav mode
# Key-repeat pacing for joystick nav. Without this a single flick emitted two or
# three Nav events at once, because one poll could carry several NAV_STEPs worth
# of accumulated travel. One nudge must mean exactly one step.
NAV_REPEAT_DELAY = 0.38  # hold this long before auto-repeat kicks in
NAV_REPEAT_INTERVAL = 0.14  # then one step per this long while held
NAV_IDLE_RESET = 0.20  # no motion for this long ⇒ stick re-centred


class InputReader:
    """Polls all input devices and yields :data:`Event` intents.

    ``poll(timeout)`` waits at most ``timeout`` seconds (0 = return immediately)
    so the runtime can interleave ticks (``fb.unblank``). Construct with
    already-open devices (tests), or use :meth:`open` to discover them on the
    deck. ``pointer_mode`` (default nav) is flipped by a screen/app that wants a
    cursor instead of directional navigation.
    """

    def __init__(
        self,
        touch: Device | None = None,
        controller: Device | None = None,
        *,
        keyboards: list[Device] | None = None,
        pointers: list[Device] | None = None,
        cal: dict | None = None,
        cal_path: str = DEFAULT_CAL,
        size: tuple[int, int] = PANEL_SIZE,
        keymap: dict[int, tuple] | None = None,
        nav_step: int = NAV_STEP,
        pointer_mode: bool = False,
    ) -> None:
        self.touch = touch
        self.controller = controller
        self.keyboards = list(keyboards or [])
        self.pointers = list(pointers or [])
        self.cal = cal if cal is not None else load_cal(cal_path)
        self.width, self.height = size
        self.keymap = keymap if keymap is not None else dict(DEFAULT_CONTROLLER_MAP)
        self.nav_step = nav_step
        self.pointer_mode = pointer_mode
        self._controller_name = BUTTONS_NAME
        self._sel = selectors.DefaultSelector()
        self._roles: dict[int, str] = {}
        self._paths: set[str] = set()  # device paths already registered (hotplug dedup)
        for dev, role in self._device_roles():
            self._register(dev, role)
        # touch state (mirrors the daemon's press/release latch, minus gestures)
        self._rx = 0
        self._ry = 0
        self._pressed = False
        self._down: tuple[int, int] | None = None
        self._down_raw: tuple[int, int] | None = None
        self._touch_samples: list[tuple[int, int]] = []
        # keyboard modifier state; pointer accumulators
        self._mods = {"shift": False, "ctrl": False, "alt": False}
        self._ax = 0
        self._ay = 0
        # joystick nav pacing (see _drain_nav)
        self._nav_last = 0.0  # when the last Nav was emitted
        self._nav_reps = 0  # 0 = next emit is the initial step
        self._nav_motion = 0.0  # when pointer motion was last seen

    def _device_roles(self) -> list[tuple[Device, str]]:
        out: list[tuple[Device, str]] = []
        if self.touch is not None:
            out.append((self.touch, TOUCH))
        if self.controller is not None:
            out.append((self.controller, CONTROLLER))
        out += [(d, KEYBOARD) for d in self.keyboards]
        out += [(d, POINTER) for d in self.pointers]
        return out

    def _register(self, dev: Device, role: str) -> None:
        """Wire one device into the selector + role/path tracking."""
        self._sel.register(dev.fd, selectors.EVENT_READ, data=dev)
        self._roles[dev.fd] = role
        path = getattr(dev, "path", None)
        if path is not None:
            self._paths.add(path)

    def _unregister(self, dev: Device) -> None:
        """Drop a device (disconnected / errored) and close it."""
        with contextlib.suppress(KeyError):
            self._sel.unregister(dev.fd)
        self._roles.pop(dev.fd, None)
        path = getattr(dev, "path", None)
        if path is not None:
            self._paths.discard(path)
        for bucket in (self.keyboards, self.pointers):
            if dev in bucket:
                bucket.remove(dev)
        if dev is self.touch:
            self.touch = None
        if dev is self.controller:
            self.controller = None
        with contextlib.suppress(OSError):
            dev.close()

    def rescan(self, devices: list[Any] | None = None) -> int:
        """Pick up newly-connected devices (BT keyboard/mouse hotplug).

        Enumerates evdev, skipping paths already registered, and adds any new
        keyboard/pointer (and touch/controller if still missing). ``devices``
        injects candidates for tests. Returns how many were added; a cheap
        no-op when evdev is unavailable. Call periodically from the loop.
        """
        if devices is None:
            try:
                from evdev import InputDevice, list_devices
            except ImportError:
                return 0
            devices = []
            for path in sorted(list_devices()):
                if path in self._paths:
                    continue
                with contextlib.suppress(OSError):
                    devices.append(InputDevice(path))
        added = 0
        for dev in devices:
            if dev.fd in self._roles:  # already registered (dedup by fd)
                continue
            role = classify(dev, self._controller_name)
            if role == KEYBOARD:
                self.keyboards.append(dev)
            elif role == POINTER:
                self.pointers.append(dev)
            elif role == TOUCH and self.touch is None:
                self.touch = dev
            elif role == CONTROLLER and self.controller is None:
                self.controller = dev
            else:
                path = getattr(dev, "path", None)
                if path is not None:
                    self._paths.add(path)  # remember so we don't re-open it each scan
                with contextlib.suppress(OSError):
                    dev.close()
                continue
            self._register(dev, role)
            added += 1
        return added

    @classmethod
    def open(
        cls,
        *,
        cal_path: str = DEFAULT_CAL,
        size: tuple[int, int] = PANEL_SIZE,
        controller_name: str = BUTTONS_NAME,
    ) -> InputReader:
        """Discover the deck's devices by role and build a reader."""
        touch = controller = None
        keyboards: list[Any] = []
        pointers: list[Any] = []
        for dev in _enumerate_evdev():
            role = classify(dev, controller_name)
            if role == TOUCH and touch is None:
                touch = dev
            elif role == CONTROLLER and controller is None:
                controller = dev
            elif role == KEYBOARD:
                keyboards.append(dev)
            elif role == POINTER:
                pointers.append(dev)
            else:
                with contextlib.suppress(OSError):
                    dev.close()
        reader = cls(
            touch=touch,
            controller=controller,
            keyboards=keyboards,
            pointers=pointers,
            cal_path=cal_path,
            size=size,
        )
        reader._controller_name = controller_name
        return reader

    @property
    def has_touch(self) -> bool:
        return self.touch is not None

    @property
    def has_buttons(self) -> bool:
        return self.controller is not None

    @property
    def has_keyboard(self) -> bool:
        return bool(self.keyboards)

    def poll(self, timeout: float | None = 0.0) -> list[Event]:
        """Return the intents that arrived within ``timeout`` seconds (may be [])."""
        if not self._roles:
            return []
        out: list[Event] = []
        for key, _mask in self._sel.select(timeout):
            dev = key.data
            role = self._roles.get(key.fd)
            if role is None:
                continue
            try:
                events = list(dev.read())
            except OSError:
                self._unregister(dev)  # device gone (BT disconnect) — drop it
                continue
            if role == TOUCH:
                out.extend(self._touch_events(events))
            elif role == CONTROLLER:
                out.extend(self._controller_events(events))
            elif role == KEYBOARD:
                out.extend(self._keyboard_events(events))
            elif role == POINTER:
                out.extend(self._pointer_events(events))
        return out

    def close(self) -> None:
        """Release the selector and every device."""
        self._sel.close()
        for dev, _ in self._device_roles():
            with contextlib.suppress(OSError):
                dev.close()

    # --- per-role decoders ---------------------------------------------------

    def _touch_events(self, events: list[Any]) -> list[TouchTap]:
        """Emit a tap on release at the median position of the whole press.

        ADS7846/XPT2046 panels commonly report a displaced first sample while
        contact pressure settles.  A median rejects that transient without
        making a small amount of finger or stylus drift move the final tap.
        """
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
                    self._down_raw = (self._rx, self._ry)
                    self._touch_samples = [(self._rx, self._ry)]
                elif self._pressed and self._down is not None:
                    self._touch_samples.append((self._rx, self._ry))
                elif not self._pressed and self._down is not None:
                    raw_x = int(round(median(x for x, _ in self._touch_samples)))
                    raw_y = int(round(median(y for _, y in self._touch_samples)))
                    point = raw_to_pixel(raw_x, raw_y, self.cal, self.width, self.height)
                    taps.append(TouchTap(*point, raw=(raw_x, raw_y)))
                    self._down = None
                    self._down_raw = None
                    self._touch_samples = []
        return taps

    def _controller_events(self, events: list[Any]) -> list[Event]:
        """Key-down (value 1) of a mapped controller code → its intent."""
        out: list[Event] = []
        for ev in events:
            if ev.type != EV_KEY or ev.value != 1:
                continue
            spec = self.keymap.get(ev.code)
            if spec is not None:
                intent = _intent_from_spec(spec)
                if intent is not None:
                    out.append(intent)
        return out

    def _keyboard_events(self, events: list[Any]) -> list[Event]:
        """Decode a typing keyboard to :class:`Key` intents (with modifier state)."""
        out: list[Event] = []
        for ev in events:
            if ev.type != EV_KEY:
                continue
            mod = _MODIFIERS.get(ev.code)
            if mod is not None:
                if ev.value in (0, 1):  # ignore autorepeat for modifiers
                    self._mods[mod] = ev.value == 1
                continue
            if ev.value not in (1, 2):  # key down or autorepeat only
                continue
            key = self._decode_key(ev.code)
            if key is not None:
                out.append(key)
        return out

    def _decode_key(self, code: int) -> Key | None:
        ctrl, alt, shift = self._mods["ctrl"], self._mods["alt"], self._mods["shift"]
        if code == KEY_SPACE:
            return Key("space", " ", ctrl, alt, shift)
        if code in _KEY_NAMED:
            return Key(_KEY_NAMED[code], "", ctrl, alt, shift)
        pair = _KEY_CHARS.get(code)
        if pair is None:
            return None
        base, shifted = pair
        text = shifted if shift else base
        return Key(base, text, ctrl, alt, shift)

    def _pointer_events(self, events: list[Any]) -> list[Event]:
        """Mouse motion → Nav (nav mode) or Pointer; wheel → Scroll; click → Select."""
        dx = dy = wheel = 0
        clicks: list[Event] = []
        for ev in events:
            if ev.type == EV_REL:
                if ev.code == REL_X:
                    dx += ev.value
                elif ev.code == REL_Y:
                    dy += ev.value
                elif ev.code == REL_WHEEL:
                    wheel += ev.value
            elif ev.type == EV_KEY and ev.code == BTN_LEFT and ev.value == 1:
                clicks.append(Select())
        out: list[Event] = []
        if wheel:
            out.append(Scroll(wheel))
        if self.pointer_mode:
            if dx or dy:
                out.append(Pointer(dx, dy))
        else:
            if dx or dy:
                self._nav_motion = time.monotonic()
            self._ax += dx
            self._ay += dy
            out.extend(self._drain_nav())
        out.extend(clicks)
        return out

    def _drain_nav(self) -> list[Nav]:
        """Emit **at most one** Nav per call, paced like key-repeat.

        A flick gives exactly one step. Holding the stick repeats after
        ``NAV_REPEAT_DELAY`` and then every ``NAV_REPEAT_INTERVAL``. Emitting a
        burst per poll — which the old ``while`` loop did whenever a poll
        carried several ``nav_step``s of travel — is what made one nudge jump
        two rows.
        """
        now = time.monotonic()
        if now - self._nav_motion > NAV_IDLE_RESET:
            # stick re-centred: drop residue so it can't stack into a jump
            self._ax = self._ay = 0
            self._nav_reps = 0
            return []
        if abs(self._ax) < self.nav_step and abs(self._ay) < self.nav_step:
            return []
        if self._nav_reps == 0:
            gap = 0.0  # first step is immediate
        elif self._nav_reps == 1:
            gap = NAV_REPEAT_DELAY
        else:
            gap = NAV_REPEAT_INTERVAL
        if now - self._nav_last < gap:
            return []
        if abs(self._ax) >= abs(self._ay):
            direction = "right" if self._ax > 0 else "left"
        else:
            direction = "down" if self._ay > 0 else "up"
        self._ax = self._ay = 0  # reset, not subtract — no carry-over
        self._nav_last = now
        self._nav_reps += 1
        return [Nav(direction)]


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
