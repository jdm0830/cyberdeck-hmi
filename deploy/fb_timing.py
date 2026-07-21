#!/usr/bin/env python3
"""Milestone-1 harness: prove the fb HMI pipeline works and is fast enough.

Draws a colourful mock screen via Canvas -> FrameBuffer (so we SEE full colour
through our own renderer, not just raw fbtest bars), then times full-frame and
partial-rect writes. Run with the cyberdeck-tui service stopped + fbcon unbound.
"""

import sys
import time

sys.path.insert(0, "/opt/cyberdeck-tui")

from src.fb.canvas import Canvas  # noqa: E402
from src.fb.framebuffer import FrameBuffer  # noqa: E402


def bench(label, fn, n):
    fn()  # warm
    t = time.monotonic()
    for _ in range(n):
        fn()
    dt = (time.monotonic() - t) / n * 1000
    print(f"  {label:<34} {dt:7.2f} ms  ({1000/dt:6.1f} /s)")


def main():
    fb = FrameBuffer()
    cv = Canvas(fb.width, fb.height)
    print(f"panel {fb.width}x{fb.height} stride={fb.stride} frame={fb.frame_bytes}B")

    # --- draw a mock region-composited screen in FULL colour -----------------
    cv.fill_rect(0, 0, fb.width, fb.height, (10, 10, 14))          # background
    cv.fill_rect(0, 0, fb.width, 20, (0, 170, 0))                  # status bar (green)
    tiles = [(0, 200, 0), (200, 40, 40), (40, 90, 255), (220, 180, 0),
             (0, 200, 200), (220, 0, 220)]                        # 6 colour tiles
    for i, col in enumerate(tiles):
        tx = 8 + (i % 3) * 104
        ty = 32 + (i // 3) * 96
        cv.fill_rect(tx, ty, 96, 88, col)
    full = cv.to_rgb565()
    fb.blit_full(full)

    # --- timing --------------------------------------------------------------
    print("timing:")
    bench("to_rgb565 full frame", lambda: cv.to_rgb565(), 30)
    bench("blit_full (whole panel)", lambda: fb.blit_full(full), 30)

    bar = cv.to_rgb565(box=(0, 0, fb.width, 20))
    bench("blit_rect statusbar 320x20 (1 write)", lambda: fb.blit_rect(0, 0, fb.width, 20, bar), 60)

    btn = cv.to_rgb565(box=(8, 32, 8 + 96, 32 + 88))
    bench("blit_rect tile 96x88 (per-row)", lambda: fb.blit_rect(8, 32, 96, 88, btn), 60)

    sm = cv.to_rgb565(box=(0, 0, 40, 40))
    bench("blit_rect small 40x40 (per-row)", lambda: fb.blit_rect(0, 0, 40, 40, sm), 100)

    render_and_full = lambda: (cv.to_rgb565(), fb.blit_full(cv.to_rgb565()))  # noqa: E731
    bench("render+blit_full (worst case)", render_and_full, 20)

    print("holding the mock screen (Ctrl-C / stop unit to exit)...")
    fb.blit_full(full)
    for _ in range(120):
        time.sleep(5)
        fb.blit_full(full)  # keep it up against console blanking


if __name__ == "__main__":
    main()
