# CyberDeckOS — Idle Watcher

"""Idle-driven screensaver helper.

The app can't be edited by this feature, so this module ships a reusable
:class:`IdleWatcher` the app can mix in (or wrap) to push the ``"screensaver"``
screen after N idle seconds, dimming the backlight on the way in and restoring
it on resume. It deliberately holds no Textual imports at module import time so
it stays cheap and easy to unit-test.

Usage from the app (see the screensaver screen's integration notes)::

    from .services.idle_watcher import IdleWatcher

    watcher = IdleWatcher(self, screen_name="screensaver")
    # call watcher.start() once after mount, watcher.poke() on key/mouse events.

The watcher uses a monotonic clock so it is robust against wall-clock changes.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..services.backlight import Backlight


class _AppLike(Protocol):
    """The slice of a Textual App the watcher relies on."""

    @property
    def screen(self) -> object: ...

    def push_screen(self, screen: str) -> object: ...

    def set_interval(self, interval: float, callback: object) -> object: ...


# Default: dim the panel to this percent while the screensaver is showing.
DIM_PERCENT = 10
# Default: trip the screensaver after this many idle seconds.
DEFAULT_IDLE_SECONDS = 120.0
# How often the watcher checks the idle clock.
POLL_INTERVAL = 1.0


class IdleWatcher:
    """Tracks activity and pushes the screensaver once idle.

    The watcher is intentionally side-effect free until :meth:`start` is called.
    It restores the pre-dim brightness when the screensaver is dismissed (the
    screen is no longer at the top of the stack).
    """

    def __init__(
        self,
        app: _AppLike,
        *,
        screen_name: str = "screensaver",
        idle_seconds: float = DEFAULT_IDLE_SECONDS,
        backlight: Backlight | None = None,
        dim_percent: int = DIM_PERCENT,
    ) -> None:
        self.app = app
        self.screen_name = screen_name
        self.idle_seconds = max(5.0, float(idle_seconds))
        self.dim_percent = max(0, min(100, dim_percent))
        self._bl = backlight
        self._last_active = time.monotonic()
        self._active = False  # screensaver currently shown by us?
        self._saved_percent: int | None = None
        self._timer = None

    # -- lifecycle --------------------------------------------------------- #

    def start(self) -> None:
        """Begin polling. Safe to call once after the app mounts."""
        self.poke()
        self._timer = self.app.set_interval(POLL_INTERVAL, self.tick)

    def stop(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None

    def poke(self) -> None:
        """Register activity (call from key/mouse handlers). Resets the clock.

        If the screensaver is currently showing because of us, restore the
        brightness — the screen itself pops on input, this just undoes the dim.
        """
        self._last_active = time.monotonic()
        if self._active:
            self._restore()
            self._active = False

    # -- polling ----------------------------------------------------------- #

    def idle_for(self, now: float | None = None) -> float:
        now = time.monotonic() if now is None else now
        return now - self._last_active

    def should_trip(self, now: float | None = None) -> bool:
        return not self._active and self.idle_for(now) >= self.idle_seconds

    def tick(self) -> None:
        """Poll callback: push the screensaver if we've been idle long enough."""
        if self.should_trip():
            self._trip()

    # -- effects ----------------------------------------------------------- #

    def _trip(self) -> None:
        self._active = True
        self._dim()
        try:
            self.app.push_screen(self.screen_name)
        except Exception:  # noqa: BLE001 - never crash the app over a screensaver
            self._active = False
            self._restore()

    def _dim(self) -> None:
        if self._bl is None:
            return
        try:
            self._saved_percent = self._bl.percent()
            self._bl.set_percent(self.dim_percent)
        except (OSError, ValueError):
            self._saved_percent = None

    def _restore(self) -> None:
        if self._bl is None or self._saved_percent is None:
            return
        try:
            self._bl.set_percent(self._saved_percent)
        except (OSError, ValueError):
            pass
        finally:
            self._saved_percent = None
