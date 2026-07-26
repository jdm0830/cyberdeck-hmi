#!/usr/bin/env python3
"""Matrix rain seen THROUGH the Jack (skull) cutout, straight onto /dev/fb0.

The set piece that proved the fb HMI could do per-glyph gradients and alpha
compositing on the SPI panel. The renderer itself now lives in
``src/fb/screensaver.py`` (the HMI's idle screensaver imports it), so this stays
a thin standalone driver: run it to eyeball the effect without the HMI.

Run with the cyberdeck-tui service stopped + fbcon unbound.

Jack silhouette: drop a real one at ``assets/jack.png`` — either a bright skull
on black OR a black overlay with a transparent cutout; both are detected.
Otherwise a procedural skull is used.
"""

import argparse
import os
import sys
import time

sys.path.insert(0, os.environ.get("CYBERDECK_ROOT", "/opt/cyberdeck-tui"))

from src.fb.framebuffer import FrameBuffer  # noqa: E402
from src.fb.screensaver import RainField, load_jack_mask, to_rgb565  # noqa: E402

ROOT = os.environ.get("CYBERDECK_ROOT", "/opt/cyberdeck-tui")


def main() -> None:
    parser = argparse.ArgumentParser(description="Matrix rain on /dev/fb0")
    parser.add_argument("--seconds", type=float, default=600, help="how long to run")
    parser.add_argument("--fps", type=float, default=20, help="target frame rate")
    parser.add_argument("--plain", action="store_true", help="full-screen rain (no Jack mask)")
    args = parser.parse_args()

    fb = FrameBuffer()
    fb.unblank()
    mask = None if args.plain else load_jack_mask(fb.width, fb.height, f"{ROOT}/assets")
    field = RainField(fb.width, fb.height, mask=mask)
    print(
        f"cell={field.cell_w}x{field.cell_h} cols={field.cols} glyphs={len(field.charset)}",
        flush=True,
    )

    frames, t0 = 0, time.monotonic()
    report = t0
    while time.monotonic() - t0 < args.seconds:
        fb.blit_full(to_rgb565(field.step()))
        frames += 1
        now = time.monotonic()
        if now - report >= 1.0:
            fb.unblank()
            print(f"fps={frames / (now - report):5.1f}", flush=True)
            frames, report = 0, now
        time.sleep(max(0.0, 1.0 / args.fps))


if __name__ == "__main__":
    main()
