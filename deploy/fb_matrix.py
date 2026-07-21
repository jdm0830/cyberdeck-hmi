#!/usr/bin/env python3
"""Matrix-rain seen THROUGH a Jack (skull) cutout: the screen is black except
where the skull is, and the green rain streams through that silhouette. Shows off
the fb HMI doing real per-glyph green gradients + alpha compositing.

Run with the cyberdeck-tui service stopped + fbcon unbound.

Jack silhouette: drop a real one at /opt/cyberdeck-tui/assets/jack.png —
either a bright skull on black, OR a black overlay with a transparent cutout;
both are detected. Otherwise a procedural ☠ skull is used.
"""

import glob
import math
import os
import random
import sys
import time

sys.path.insert(0, "/opt/cyberdeck-tui")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from src.fb.framebuffer import FrameBuffer  # noqa: E402

ROOT = "/opt/cyberdeck-tui"
random.seed(1337)


def find_font(patterns):
    for pat in patterns:
        for path in sorted(glob.glob(pat)):
            return path
    return None


KATA_FONT = find_font(
    ["/usr/share/fonts/opentype/noto/NotoSansMonoCJK*.otf",
     "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]
)
DEJAVU_SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
MONO_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

RAIN_SIZE = 15
rain_font_path = KATA_FONT or MONO_BOLD
try:
    RAIN_FONT = ImageFont.truetype(rain_font_path, RAIN_SIZE, index=0)
except OSError:
    RAIN_FONT = ImageFont.truetype(MONO_BOLD, RAIN_SIZE)
    rain_font_path = MONO_BOLD

if "CJK" in rain_font_path or "Noto" in rain_font_path:
    CHARSET = [chr(c) for c in range(0xFF66, 0xFF9E)] + list("0123456789")
else:
    CHARSET = list("0123456789ABCDEF<>[]{}/*=+$#@!?")

CELL_W = max(9, int(RAIN_FONT.getlength(CHARSET[0])) + 1)
CELL_H = RAIN_SIZE + 3
_tile_cache: dict[tuple[str, int], Image.Image] = {}


def green(level):
    if level == 0:
        return (200, 255, 205)
    if level == 1:
        return (90, 255, 130)
    t = max(0.08, 1.0 - level / 12.0)
    g = int(40 + 200 * t)
    return (0, g, int(g * 0.30))


# Faint green field so the matrix area reads as a glowing surface and the black
# eye/mouth cutouts are visible against it (pure black would blend into the rain).
FIELD = (0, 18, 7)


def tile(ch, level):
    t = _tile_cache.get((ch, level))
    if t is None:
        t = Image.new("RGB", (CELL_W, CELL_H), FIELD)
        ImageDraw.Draw(t).text((0, 0), ch, font=RAIN_FONT, fill=green(level))
        _tile_cache[(ch, level)] = t
    return t


def make_jack_mask(W, H):
    """Jack = round face + crossbones behind (both rain=255); eyes + smile cut to
    black. Big open rain areas so the matrix reads clearly; no outline (it's a
    mask). Matches the DEF CON smiley-and-crossbones patch."""
    m = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(m)
    cx, cy = W // 2, H // 2
    R = int(min(W, H) * 0.30)  # face radius

    # crossbones BEHIND the face — femur/dog-bone: shaft + two lobes per end.
    # Length = screen diagonal so the ends reach the corners.
    def bone(angle):
        shaft_w = max(6, int(R * 0.20))
        bulb_r = int(shaft_w * 1.0)
        blen = int(math.hypot(W, H))
        bh = bulb_r * 4
        b = Image.new("L", (blen, bh), 0)
        bd = ImageDraw.Draw(b)
        midy = bh // 2
        bd.rounded_rectangle(
            [bulb_r, midy - shaft_w // 2, blen - bulb_r, midy + shaft_w // 2],
            radius=shaft_w // 2, fill=255,
        )
        for xc in (bulb_r + 2, blen - bulb_r - 2):
            bd.ellipse([xc - bulb_r, midy - shaft_w // 2 - bulb_r, xc + bulb_r, midy - shaft_w // 2 + bulb_r], fill=255)
            bd.ellipse([xc - bulb_r, midy + shaft_w // 2 - bulb_r, xc + bulb_r, midy + shaft_w // 2 + bulb_r], fill=255)
        b = b.rotate(angle, expand=True, resample=Image.BICUBIC)
        m.paste(255, (cx - b.width // 2, cy - b.height // 2), b)

    # Follow the screen diagonal (~37° on 320x240), NOT 45°, so the bones run
    # corner-to-corner with ends on-screen and cross at ~74°, not a square 90°.
    diag = math.degrees(math.atan2(H, W))
    bone(diag)
    bone(-diag)

    # face (rain)
    d.ellipse([cx - R, cy - R, cx + R, cy + R], fill=255)

    # features cut to black: two eyes + an upturned smile
    er, eox, eoy = int(R * 0.15), int(R * 0.38), int(R * 0.28)
    d.ellipse([cx - eox - er, cy - eoy - er, cx - eox + er, cy - eoy + er], fill=0)
    d.ellipse([cx + eox - er, cy - eoy - er, cx + eox + er, cy - eoy + er], fill=0)
    d.arc(
        [cx - int(R * 0.6), cy - int(R * 0.22), cx + int(R * 0.6), cy + int(R * 0.55)],
        start=25, end=155, fill=0, width=max(5, int(R * 0.13)),
    )
    return m


def load_jack_mask(W, H):
    p = f"{ROOT}/assets/jack.png"  # user-provided Jack (only this is loaded)
    if os.path.exists(p):
        im = Image.open(p).convert("RGBA").resize((W, H))
        _, _, _, a = im.split()
        if a.getextrema()[0] < 250:  # real transparency: cutout = rain shows
            return a.point(lambda v: 255 if v < 128 else 0)
        return im.convert("L").point(lambda v: 255 if v > 90 else 0)  # bright = show
    m = make_jack_mask(W, H)
    m.save(f"{ROOT}/assets/jack_mask.png")  # view-only export of the fallback
    return m


def to_rgb565(img):
    a = np.asarray(img, dtype=np.uint16)
    return (((a[:, :, 0] >> 3) << 11) | ((a[:, :, 1] >> 2) << 5) | (a[:, :, 2] >> 3)).astype("<u2").tobytes()


def main():
    fb = FrameBuffer()
    fb.unblank()
    W, H = fb.width, fb.height
    cols, rows = W // CELL_W, H // CELL_H + 2

    heads = [random.randint(-rows, 0) * 1.0 for _ in range(cols)]
    speeds = [random.uniform(0.25, 0.7) for _ in range(cols)]
    lengths = [random.randint(6, rows) for _ in range(cols)]
    chars = [[random.choice(CHARSET) for _ in range(rows)] for _ in range(cols)]

    mask = load_jack_mask(W, H)
    black = Image.new("RGB", (W, H), (0, 0, 0))
    rain = Image.new("RGB", (W, H), FIELD)
    fb.blit_full(to_rgb565(black))  # clear any prior render (kills ghosting)
    print(f"font={os.path.basename(rain_font_path)} cell={CELL_W}x{CELL_H} cols={cols}", flush=True)

    n, t0 = 0, time.monotonic()
    report = t0
    while time.monotonic() - t0 < 600:
        rain.paste(FIELD, (0, 0, W, H))
        for c in range(cols):
            head = heads[c]
            for i in range(lengths[c]):
                r = int(head) - i
                if 0 <= r < rows:
                    if random.random() < 0.03:
                        chars[c][r] = random.choice(CHARSET)
                    rain.paste(tile(chars[c][r], i), (c * CELL_W, r * CELL_H))
            heads[c] += speeds[c]
            if head - lengths[c] > rows:
                heads[c] = random.uniform(-rows, 0)
                speeds[c] = random.uniform(0.25, 0.7)
                lengths[c] = random.randint(6, rows)

        out = Image.composite(rain, black, mask)  # rain only inside Jack
        fb.blit_full(to_rgb565(out))

        n += 1
        now = time.monotonic()
        if now - report >= 1.0:
            fb.unblank()
            print(f"fps={n / (now - report):5.1f}", flush=True)
            n, report = 0, now
        time.sleep(0.01)


if __name__ == "__main__":
    main()
