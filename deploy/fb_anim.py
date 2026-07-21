#!/usr/bin/env python3
"""Motion test: bounce a block (partial dirty-rect writes) + cycle the status bar
colour, to feel the panel's real refresh with the fb HMI pipeline. Reports fps.

Run with the cyberdeck-tui service stopped + fbcon unbound.
"""

import colorsys
import sys
import time

sys.path.insert(0, "/opt/cyberdeck-tui")

from src.fb.canvas import Canvas  # noqa: E402
from src.fb.framebuffer import FrameBuffer  # noqa: E402

BG = (10, 10, 14)
BAR_H = 20
BLOCK = 34


def push(fb, cv, x, y, w, h):
    """Blit a canvas rect to the panel."""
    fb.blit_rect(x, y, w, h, cv.to_rgb565(box=(x, y, x + w, y + h)))


def main():
    fb = FrameBuffer()
    cv = Canvas(fb.width, fb.height)
    W, H = fb.width, fb.height

    # base scene
    cv.fill_rect(0, 0, W, H, BG)
    cv.fill_rect(0, 0, W, BAR_H, (0, 170, 0))
    fb.blit_full(cv.to_rgb565())

    x, y = 40.0, 60.0
    dx, dy = 3.7, 2.9
    left, top, right, bot = 0, BAR_H, W - BLOCK, H - BLOCK

    frames = 0
    t0 = time.monotonic()
    report = t0
    hue = 0.0
    target_dt = 1 / 60  # pace so motion is visible; report if we can't keep up

    while time.monotonic() - t0 < 600:
        loop_start = time.monotonic()

        # erase old block (redraw background patch)
        ox, oy = int(x), int(y)
        cv.fill_rect(ox, oy, BLOCK, BLOCK, BG)
        push(fb, cv, ox, oy, BLOCK, BLOCK)

        # move + bounce
        x += dx
        y += dy
        if x <= left or x >= right:
            dx = -dx
            x = max(left, min(right, x))
        if y <= top or y >= bot:
            dy = -dy
            y = max(top, min(bot, y))

        # draw new block (bright cyan-green so it pops)
        nx, ny = int(x), int(y)
        cv.fill_rect(nx, ny, BLOCK, BLOCK, (0, 230, 120))
        push(fb, cv, nx, ny, BLOCK, BLOCK)

        # cycle the status bar colour every few frames
        if frames % 2 == 0:
            hue = (hue + 0.01) % 1.0
            r, g, b = (int(c * 255) for c in colorsys.hsv_to_rgb(hue, 1, 0.9))
            cv.fill_rect(0, 0, W, BAR_H, (r, g, b))
            push(fb, cv, 0, 0, W, BAR_H)

        frames += 1
        now = time.monotonic()
        if now - report >= 1.0:
            print(f"fps={frames / (now - report):5.1f}", flush=True)
            frames = 0
            report = now

        sleep = target_dt - (now - loop_start)
        if sleep > 0:
            time.sleep(sleep)


if __name__ == "__main__":
    main()
