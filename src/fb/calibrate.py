# CyberDeck framebuffer HMI — touch calibration, as a screen

"""Touch calibration driven by the HMI's own loop, not a separate process.

Calibration used to be ``deploy/fb_touch_calibrate.py``: a standalone script that
systemd started with ``Conflicts=fb-hmi`` so it could seize ``/dev/fb0``. That
cost a service handoff, a blank panel between stop and start, its own input
plumbing, and a hand-rolled debounce whose settle window made the verify pass
feel like it had hung.

Here it is a *screen*. The runtime already owns the framebuffer, already reads
touch, and already redraws on demand, so calibration is a small state machine
over taps the runtime is receiving anyway:

    ready → (4 targets) → verify → done

The fit itself (:func:`fit_axis`, :func:`solve_cal`) is pure and has no device or
framebuffer dependency, so it is unit-tested directly and shared with the
standalone tool, which is still wanted for a headless first boot.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from typing import Any

CORNERS = ("TOP-LEFT", "TOP-RIGHT", "BOTTOM-RIGHT", "BOTTOM-LEFT")
DEFAULT_INSET = 28
# Reject a tap whose raw sample sits absurdly far from the others collected for
# the same corner — a brush across the panel, not a point.
TAP_MAX_SPREAD = 400


def fit_axis(
    raw_a: float, px_a: int, raw_b: float, px_b: int, size: int
) -> tuple[int, int, bool]:
    """Fit one axis from two (raw, pixel) points; return (raw_min, raw_max, invert).

    The targets sit at known INSET pixels, not at the panel's physical corners,
    so this extrapolates the line out to the screen edges. Fitting to the taps
    themselves would compress the usable range by the inset at every edge.
    """
    if px_b == px_a:
        raise ValueError("calibration targets share a pixel coordinate")
    slope = (raw_b - raw_a) / (px_b - px_a)
    raw_at_0 = raw_a - slope * px_a
    raw_at_max = raw_a + slope * (size - 1 - px_a)
    invert = raw_at_max < raw_at_0
    lo, hi = sorted((raw_at_0, raw_at_max))
    return int(round(lo)), int(round(hi)), invert


def solve_cal(
    samples: list[tuple[int, int]], size: tuple[int, int], inset: int
) -> dict[str, Any]:
    """Build a calibration dict from four corner samples, in CORNERS order."""
    if len(samples) != 4:
        raise ValueError(f"need 4 corner samples, got {len(samples)}")
    width, height = size
    tl, tr, br, bl = samples
    # Does raw-X or raw-Y track left→right? The bigger delta across the top wins.
    dx_x = abs(tr[0] - tl[0])
    dx_y = abs(tr[1] - tl[1])
    swap_xy = dx_y > dx_x

    left_px, right_px = inset, width - 1 - inset
    top_py, bottom_py = inset, height - 1 - inset
    if swap_xy:
        hx_a, hx_b = tl[1], tr[1]
        vy_a, vy_b = tl[0], bl[0]
    else:
        hx_a, hx_b = tl[0], tr[0]
        vy_a, vy_b = tl[1], bl[1]

    x_min, x_max, invert_x = fit_axis(hx_a, left_px, hx_b, right_px, width)
    y_min, y_max, invert_y = fit_axis(vy_a, top_py, vy_b, bottom_py, height)
    return {
        "swap_xy": swap_xy,
        "invert_x": invert_x,
        "invert_y": invert_y,
        "x_min": x_min,
        "x_max": x_max,
        "y_min": y_min,
        "y_max": y_max,
    }


def targets(width: int, height: int, inset: int = DEFAULT_INSET) -> list[tuple[int, int]]:
    """Target pixel positions in CORNERS order."""
    return [
        (inset, inset),
        (width - 1 - inset, inset),
        (width - 1 - inset, height - 1 - inset),
        (inset, height - 1 - inset),
    ]


def write_cal(cal: dict[str, Any], path: str) -> None:
    """Write *cal*, backing up any existing file first."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        shutil.copy2(path, path + ".bak")
    with open(path, "w") as fh:
        json.dump(cal, fh, indent=2)
        fh.write("\n")


@dataclass
class Calibration:
    """State machine for the calibration screen.

    Holds no device handles and does no drawing — the runtime feeds it taps and
    asks it what to render. That is what makes it testable without a panel, and
    what lets it run inside the HMI's existing loop with no framebuffer handoff.
    """

    width: int
    height: int
    inset: int = DEFAULT_INSET
    samples: list[tuple[int, int]] = field(default_factory=list)
    cal: dict[str, Any] | None = None
    verifying: bool = False
    done: bool = False
    dots: list[tuple[int, int]] = field(default_factory=list)

    @property
    def index(self) -> int:
        """Which corner is being collected (0-3)."""
        return len(self.samples)

    @property
    def target(self) -> tuple[int, int] | None:
        """Pixel position of the current target, or None once collecting is done."""
        if self.verifying or self.index >= len(CORNERS):
            return None
        return targets(self.width, self.height, self.inset)[self.index]

    @property
    def label(self) -> str:
        if self.done:
            return "saved"
        if self.verifying:
            return "VERIFY - tap to check, Back to finish"
        return f"Tap the target: {CORNERS[self.index]}"

    def feed(self, raw: tuple[int, int] | None) -> None:
        """Consume one tap's raw sample.

        A tap with no raw sample is ignored rather than guessed at: a synthetic
        or replayed tap must not silently corrupt a calibration.
        """
        if raw is None or self.done:
            return
        if self.verifying:
            return  # verify dots are placed by the runtime, which has the cal
        self.samples.append(raw)
        if len(self.samples) == len(CORNERS):
            self.cal = solve_cal(self.samples, (self.width, self.height), self.inset)
            self.verifying = True

    def finish(self) -> dict[str, Any] | None:
        """End verification; returns the calibration to persist, if any."""
        self.done = True
        return self.cal

    def restart(self) -> None:
        """Discard everything and collect again from the first corner."""
        self.samples.clear()
        self.dots.clear()
        self.cal = None
        self.verifying = False
        self.done = False
