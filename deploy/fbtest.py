#!/usr/bin/env python3
"""Direct-framebuffer colour test — bypasses fbterm entirely.

Writes raw RGB565 vertical colour bars straight to /dev/fb0 to prove what the
PANEL can display, independent of any terminal emulator. If these bars are
vivid, distinct colours then fbterm (not the panel) is the colour bottleneck,
and the graphics-mode path gives full colour.
"""
import struct
import time

W, H = 320, 240


def rgb565(r, g, b):
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


# 8 vertical bars: pure primaries + secondaries + white + orange.
BARS = [
    (255, 0, 0),      # red
    (0, 255, 0),      # green
    (0, 0, 255),      # blue
    (255, 255, 0),    # yellow
    (0, 255, 255),    # cyan
    (255, 0, 255),    # magenta
    (255, 255, 255),  # white
    (255, 128, 0),    # orange
]
n = len(BARS)

row = bytearray()
for x in range(W):
    r, g, b = BARS[min(n - 1, x * n // W)]
    row += struct.pack("<H", rgb565(r, g, b))
frame = bytes(row) * H

# Re-write periodically so console blanking can't wipe it. ~5 min.
for _ in range(60):
    with open("/dev/fb0", "wb") as f:
        f.write(frame)
    time.sleep(5)
