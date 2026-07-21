#!/usr/bin/env python3
"""Turn the DEF CON logo into a matrix-rain mask (assets/jack.png).

The logo is black Jack (smiley + crossbones) on white, with a "DEFCON" wordmark
below. We crop off the wordmark, treat black as "rain shows through", trim to the
Jack, and fit it centred on a panel-sized black canvas. The eyes/smile are white
in the logo, so they become black cutouts in the mask automatically.

    python3 deploy/extract_jack.py [LOGO] [OUT] [--crop-h N] [--size WxH]
"""

import argparse

import numpy as np
from PIL import Image

ROOT = "/opt/cyberdeck-tui"


def extract(logo_path, out_path, crop_h, size):
    im = Image.open(logo_path).convert("L")
    W, _ = im.size
    jack = im.crop((0, 0, W, crop_h))  # drop the DEFCON wordmark below the gap
    mask = Image.fromarray((np.asarray(jack) < 128).astype("uint8") * 255)
    bb = mask.getbbox()
    if bb:
        mask = mask.crop(bb)  # trim to the Jack
    pw, ph = size
    s = min(pw * 0.96 / mask.width, ph * 0.96 / mask.height)
    mask = mask.resize((int(mask.width * s), int(mask.height * s)), Image.LANCZOS)
    canvas = Image.new("L", (pw, ph), 0)
    canvas.paste(mask, ((pw - mask.width) // 2, (ph - mask.height) // 2))
    canvas = canvas.point(lambda v: 255 if v > 110 else 0)  # crisp re-threshold
    canvas.save(out_path)
    print(f"wrote {out_path} {canvas.size} coverage={np.asarray(canvas).mean() / 255 * 100:.1f}%")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("logo", nargs="?", default=f"{ROOT}/assets/defcon_logo.jpg")
    ap.add_argument("out", nargs="?", default=f"{ROOT}/assets/jack.png")
    ap.add_argument("--crop-h", type=int, default=264, help="crop the logo above this row (drops DEFCON text)")
    ap.add_argument("--size", default="320x240", help="output canvas WxH")
    args = ap.parse_args()
    w, h = (int(x) for x in args.size.lower().split("x"))
    extract(args.logo, args.out, args.crop_h, (w, h))


if __name__ == "__main__":
    main()
