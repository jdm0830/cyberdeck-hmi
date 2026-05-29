# CyberDeckOS — Touch Debounce Service

"""Resistive-touch debouncer: raw MouseDown/MouseUp → high-level gestures."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class Gesture:
    """Classified touch gesture emitted after a MouseUp event."""

    type: Literal["tap", "long_press", "swipe_left", "swipe_right", "swipe_up", "swipe_down"]
    x: int
    y: int
    duration_ms: float


class TouchDebouncer:
    """State machine that transforms noisy raw touch events into clean gestures.

    Designed for resistive touchscreens where electrical bounce and finger
    tremor produce rapid spurious down/up pairs.
    """

    DEBOUNCE_MS = 50
    LONG_PRESS_MS = 800
    TAP_MAX_MOVE_PX = 10
    SWIPE_MAX_DURATION_MS = 200

    __slots__ = ("_start_x", "_start_y", "_start_time", "_last_event_time")

    def __init__(self) -> None:
        self._start_x: int | None = None
        self._start_y: int | None = None
        self._start_time: float | None = None
        self._last_event_time: float | None = None

    def should_ignore_event(self, timestamp_ms: float) -> bool:
        """Return True if this raw event is a duplicate within the debounce window.

        Callers can filter a ``MouseDown``/``MouseUp`` before forwarding it to
        ``on_mouse_down``/``on_mouse_up``.
        """
        if self._last_event_time is None:
            return False
        return timestamp_ms - self._last_event_time < self.DEBOUNCE_MS

    def on_mouse_down(self, x: int, y: int, button: int, timestamp_ms: float) -> None:
        """Record the start of a potential gesture."""
        self._start_x = x
        self._start_y = y
        self._start_time = timestamp_ms
        self._last_event_time = timestamp_ms

    def on_mouse_up(self, x: int, y: int, button: int, timestamp_ms: float) -> Gesture | None:
        """End the gesture and return its classification, or ``None`` if ignored."""
        if self._start_time is None or self._start_x is None or self._start_y is None:
            return None

        elapsed = timestamp_ms - self._start_time
        self._last_event_time = timestamp_ms

        # 1. Bounce / tremor filter
        if elapsed < self.DEBOUNCE_MS:
            return None

        dx = x - self._start_x
        dy = y - self._start_y
        distance = (dx * dx + dy * dy) ** 0.5

        # 2. Tap / long-press
        if distance < self.TAP_MAX_MOVE_PX:
            if elapsed >= self.LONG_PRESS_MS:
                return Gesture(
                    type="long_press", x=self._start_x, y=self._start_y, duration_ms=elapsed
                )
            return Gesture(
                type="tap", x=self._start_x, y=self._start_y, duration_ms=elapsed
            )

        # 3. Swipe (fast directional movement)
        if elapsed < self.SWIPE_MAX_DURATION_MS:
            if abs(dx) > abs(dy):
                if dx > 0:
                    return Gesture(
                        type="swipe_right", x=self._start_x, y=self._start_y, duration_ms=elapsed
                    )
                return Gesture(
                    type="swipe_left", x=self._start_x, y=self._start_y, duration_ms=elapsed
                )
            if dy > 0:
                return Gesture(
                    type="swipe_down", x=self._start_x, y=self._start_y, duration_ms=elapsed
                )
            return Gesture(
                type="swipe_up", x=self._start_x, y=self._start_y, duration_ms=elapsed
            )

        # 4. Everything else is ignored
        return None
