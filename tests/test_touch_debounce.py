"""Tests for src/services/touch_debounce — gesture classification."""

import pytest
from dataclasses import FrozenInstanceError

from src.services.touch_debounce import Gesture, TouchDebouncer


class TestTouchDebouncer:
    """Unit tests for the gesture state machine."""

    @pytest.fixture
    def debouncer(self):
        return TouchDebouncer()

    def test_bounce_filter_ignores_ultra_fast_events(self, debouncer):
        debouncer.on_mouse_down(0, 0, 1, 0.0)
        g = debouncer.on_mouse_up(0, 0, 1, 1.0)  # 1ms < 50ms debounce
        assert g is None

    def test_tap(self, debouncer):
        debouncer.on_mouse_down(100, 100, 1, 0.0)
        g = debouncer.on_mouse_up(100, 100, 1, 100.0)  # 100ms
        assert g is not None
        assert g.type == "tap"
        assert g.x == 100
        assert g.y == 100

    def test_long_press(self, debouncer):
        debouncer.on_mouse_down(50, 50, 1, 0.0)
        g = debouncer.on_mouse_up(50, 50, 1, 1000.0)  # 1000ms > 800ms
        assert g is not None
        assert g.type == "long_press"

    def test_swipe_left(self, debouncer):
        debouncer.on_mouse_down(200, 100, 1, 0.0)
        g = debouncer.on_mouse_up(50, 100, 1, 50.0)  # 150px left, fast
        assert g is not None
        assert g.type == "swipe_left"

    def test_swipe_right(self, debouncer):
        debouncer.on_mouse_down(50, 100, 1, 0.0)
        g = debouncer.on_mouse_up(200, 100, 1, 50.0)
        assert g is not None
        assert g.type == "swipe_right"

    def test_swipe_up(self, debouncer):
        debouncer.on_mouse_down(100, 200, 1, 0.0)
        g = debouncer.on_mouse_up(100, 50, 1, 50.0)
        assert g is not None
        assert g.type == "swipe_up"

    def test_swipe_down(self, debouncer):
        debouncer.on_mouse_down(100, 50, 1, 0.0)
        g = debouncer.on_mouse_up(100, 200, 1, 50.0)
        assert g is not None
        assert g.type == "swipe_down"

    def test_slow_movement_not_swipe(self, debouncer):
        """Movement slower than SWIPE_MAX_DURATION_MS is ignored."""
        debouncer.on_mouse_down(100, 100, 1, 0.0)
        g = debouncer.on_mouse_up(200, 100, 1, 500.0)  # 500ms > 200ms
        assert g is None

    def test_jitter_within_tap_max_move(self, debouncer):
        """Small wiggle < 10px still counts as a tap."""
        debouncer.on_mouse_down(100, 100, 1, 0.0)
        g = debouncer.on_mouse_up(105, 102, 1, 100.0)
        assert g is not None
        assert g.type == "tap"

    def test_should_ignore_event(self, debouncer):
        debouncer.on_mouse_down(0, 0, 1, 100.0)
        assert debouncer.should_ignore_event(110.0) is True   # 10ms < 50ms
        assert debouncer.should_ignore_event(200.0) is False  # 100ms > 50ms

    def test_mouse_up_without_down(self, debouncer):
        g = debouncer.on_mouse_up(0, 0, 1, 1000.0)
        assert g is None

    def test_gesture_is_frozen(self, debouncer):
        debouncer.on_mouse_down(10, 20, 1, 0.0)
        g = debouncer.on_mouse_up(10, 20, 1, 100.0)
        with pytest.raises(FrozenInstanceError):
            g.x = 99
