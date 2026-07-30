# CyberDeck framebuffer HMI — glyph drawers for the desktop families

"""Tool glyphs for the Apps & Editors, Games, QR & Encode and Wordlists families.

Every drawer fills its ``s x s`` box two-tone — ``bright`` subject, ``dim``
detail — per the contract in :mod:`src.fb.glyphs._util`. One convention local
to this module: the Games glyphs are arcade sprites, so they are built from
chunky filled rects and fat strokes rather than thin outlines — at 16px a
sprite only survives as a solid silhouette.
"""

from __future__ import annotations

from PIL import ImageDraw

from src.fb.glyphs._util import RGB, A, Drawer, arc, dot, line, magnifier, poly, rect, ring, w


def _draw_angled_arrow(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # two vertical parallelograms whose diagonal cuts interlock (the nvim mark)
    poly(
        d,
        [(s * 0.18, s * 0.10), (s * 0.44, s * 0.40), (s * 0.44, s * 0.90), (s * 0.18, s * 0.90)],
        bright,
    )
    poly(
        d,
        [(s * 0.82, s * 0.90), (s * 0.56, s * 0.60), (s * 0.56, s * 0.10), (s * 0.82, s * 0.10)],
        dim,
    )


def _draw_barcode(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    for x, bw, y1, color in (
        (0.10, 0.07, 0.84, bright),
        (0.24, 0.04, 0.72, dim),
        (0.37, 0.10, 0.84, bright),
        (0.53, 0.04, 0.72, dim),
        (0.64, 0.06, 0.78, bright),
        (0.78, 0.10, 0.84, dim),
    ):
        rect(d, (s * x, s * 0.16, s * (x + bw), s * y1), color)


def _draw_bat_wings(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    left = [(0.50, 0.40), (0.04, 0.12), (0.12, 0.58), (0.27, 0.46), (0.38, 0.64), (0.50, 0.54)]
    poly(d, [(s * x, s * y) for x, y in left], bright)
    poly(d, [(s * (1 - x), s * y) for x, y in left], bright)
    d.ellipse((s * 0.42, s * 0.28, s * 0.58, s * 0.66), fill=(*dim, A))


def _draw_braces(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # each brace is four quarter-arcs of r = quarter height, so they chain
    # exactly: hook, out to the mid tip, back from the tip, hook
    stroke = w(s, 0.1)
    r = s * 0.175
    top, bot = s * 0.15 + r, s * 0.85 - r
    x = s * 0.28
    arc(d, x + r, top, r, 180, 270, bright, stroke)
    arc(d, x - r, top, r, 0, 90, bright, stroke)
    arc(d, x - r, bot, r, 270, 360, bright, stroke)
    arc(d, x + r, bot, r, 90, 180, bright, stroke)
    x = s * 0.72
    arc(d, x - r, top, r, 270, 360, dim, stroke)
    arc(d, x + r, top, r, 90, 180, dim, stroke)
    arc(d, x + r, bot, r, 180, 270, dim, stroke)
    arc(d, x - r, bot, r, 0, 90, dim, stroke)


def _draw_buggy(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.14, s * 0.38, s * 0.86, s * 0.60), bright)
    dot(d, s * 0.32, s * 0.70, s * 0.11, bright)
    dot(d, s * 0.68, s * 0.70, s * 0.11, bright)
    lw = w(s)
    line(d, [(s * 0.04, s * 0.88), (s * 0.40, s * 0.88)], dim, lw)
    arc(d, s * 0.47, s * 0.88, s * 0.07, 0, 180, dim, lw)  # crater dip
    line(d, [(s * 0.54, s * 0.88), (s * 0.96, s * 0.88)], dim, lw)


def _draw_camera(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s)
    rect(d, (s * 0.28, s * 0.20, s * 0.50, s * 0.30), bright)  # top bump
    d.rounded_rectangle(
        (s * 0.08, s * 0.30, s * 0.92, s * 0.84),
        radius=s * 0.08,
        outline=(*bright, A),
        width=stroke,
    )
    ring(d, s * 0.50, s * 0.57, s * 0.16, dim, stroke)


def _draw_coin_stack(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    for cy in (0.70, 0.53, 0.36):  # bottom-up so upper coins overlap lower rims
        box = (s * 0.20, s * (cy - 0.12), s * 0.80, s * (cy + 0.12))
        d.ellipse(box, fill=(*bright, A), outline=(*dim, A), width=w(s, 0.06))


def _draw_diamond_v(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    poly(
        d,
        [(s * 0.50, s * 0.08), (s * 0.92, s * 0.50), (s * 0.50, s * 0.92), (s * 0.08, s * 0.50)],
        bright,
    )
    line(d, [(s * 0.38, s * 0.22), (s * 0.50, s * 0.54), (s * 0.62, s * 0.22)], dim, w(s, 0.11))


def _draw_digital_rain(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    lw = w(s)
    for x, y0, y1 in ((0.24, 0.06, 0.50), (0.50, 0.20, 0.72), (0.76, 0.02, 0.36)):
        yy = y0
        while yy < y1:
            line(d, [(s * x, s * yy), (s * x, s * (yy + 0.08))], dim, lw)
            yy += 0.16
        dot(d, s * x, s * (y1 + 0.08), s * 0.07, bright)


def _draw_doc_lines(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    page = [(0.62, 0.10), (0.24, 0.10), (0.24, 0.90), (0.76, 0.90), (0.76, 0.26), (0.62, 0.10)]
    line(d, [(s * x, s * y) for x, y in page], bright, w(s))
    poly(d, [(s * 0.62, s * 0.10), (s * 0.62, s * 0.26), (s * 0.76, s * 0.26)], dim)  # fold
    for ly in (0.44, 0.58, 0.72):
        line(d, [(s * 0.34, s * ly), (s * 0.66, s * ly)], dim, w(s, 0.07))


def _draw_flag(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    d.pieslice((s * 0.10, s * 0.80, s * 0.54, s * 1.10), 180, 360, fill=(*dim, A))  # base mound
    line(d, [(s * 0.30, s * 0.10), (s * 0.30, s * 0.88)], bright, w(s))
    poly(d, [(s * 0.34, s * 0.12), (s * 0.86, s * 0.28), (s * 0.34, s * 0.44)], bright)


def _draw_hexagon(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    pts = [(0.50, 0.08), (0.86, 0.29), (0.86, 0.71), (0.50, 0.92), (0.14, 0.71), (0.14, 0.29)]
    line(d, [(s * x, s * y) for x, y in pts + pts[:1]], bright, w(s, 0.1))
    dot(d, s * 0.50, s * 0.50, s * 0.09, dim)


def _draw_ibeam(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    line(d, [(s * 0.50, s * 0.14), (s * 0.50, s * 0.86)], bright, w(s, 0.1))
    for y in (0.14, 0.86):
        line(d, [(s * 0.34, s * y), (s * 0.66, s * y)], dim, w(s, 0.09))


def _draw_invader(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.30, s * 0.26, s * 0.70, s * 0.42), bright)  # head
    rect(d, (s * 0.16, s * 0.40, s * 0.84, s * 0.64), bright)  # body
    rect(d, (s * 0.04, s * 0.44, s * 0.16, s * 0.58), bright)  # claws
    rect(d, (s * 0.84, s * 0.44, s * 0.96, s * 0.58), bright)
    rect(d, (s * 0.22, s * 0.64, s * 0.34, s * 0.80), bright)  # legs
    rect(d, (s * 0.66, s * 0.64, s * 0.78, s * 0.80), bright)
    rect(d, (s * 0.26, s * 0.12, s * 0.34, s * 0.26), bright)  # antennae
    rect(d, (s * 0.66, s * 0.12, s * 0.74, s * 0.26), bright)
    rect(d, (s * 0.30, s * 0.46, s * 0.42, s * 0.56), dim)  # eye gaps
    rect(d, (s * 0.58, s * 0.46, s * 0.70, s * 0.56), dim)


def _draw_locomotive(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.08, s * 0.42, s * 0.60, s * 0.68), bright)  # boiler
    rect(d, (s * 0.60, s * 0.28, s * 0.88, s * 0.68), bright)  # cab
    rect(d, (s * 0.14, s * 0.26, s * 0.28, s * 0.42), bright)  # funnel
    dot(d, s * 0.26, s * 0.78, s * 0.10, dim)
    dot(d, s * 0.60, s * 0.78, s * 0.10, dim)
    dot(d, s * 0.40, s * 0.16, s * 0.05, dim)  # smoke drifting off the funnel
    dot(d, s * 0.52, s * 0.09, s * 0.04, dim)


def _draw_magnifier(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    magnifier(d, s, bright)
    arc(d, s * 0.42, s * 0.42, s * 0.15, 165, 255, dim, w(s, 0.07))  # lens glint


def _draw_pac_wedge(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    r = s * 0.32
    cx, cy = s * 0.36, s * 0.50
    d.pieslice((cx - r, cy - r, cx + r, cy + r), 35, 325, fill=(*bright, A))
    dot(d, s * 0.76, s * 0.50, s * 0.05, dim)
    dot(d, s * 0.92, s * 0.50, s * 0.05, dim)


def _draw_pencil(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    poly(
        d,
        [(s * 0.65, s * 0.21), (s * 0.79, s * 0.35), (s * 0.39, s * 0.75), (s * 0.25, s * 0.61)],
        bright,
    )
    poly(d, [(s * 0.25, s * 0.61), (s * 0.39, s * 0.75), (s * 0.12, s * 0.88)], bright)  # tip
    poly(
        d,
        [(s * 0.65, s * 0.21), (s * 0.79, s * 0.35), (s * 0.88, s * 0.26), (s * 0.74, s * 0.12)],
        dim,
    )


def _draw_prompt_chevrons(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    lw = w(s, 0.11)
    line(d, [(s * 0.12, s * 0.24), (s * 0.38, s * 0.50), (s * 0.12, s * 0.76)], bright, lw)
    line(d, [(s * 0.40, s * 0.24), (s * 0.66, s * 0.50), (s * 0.40, s * 0.76)], dim, lw)
    rect(d, (s * 0.72, s * 0.62, s * 0.90, s * 0.80), bright)  # cursor


def _draw_qr_grid(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.07)
    for x0, y0 in ((0.08, 0.08), (0.60, 0.08), (0.08, 0.60)):  # finder squares
        rect(d, (s * x0, s * y0, s * (x0 + 0.32), s * (y0 + 0.32)), bright, stroke)
        rect(d, (s * (x0 + 0.11), s * (y0 + 0.11), s * (x0 + 0.21), s * (y0 + 0.21)), bright)
    for x, y in ((0.62, 0.62), (0.78, 0.68), (0.66, 0.80), (0.86, 0.84)):
        dot(d, s * x, s * y, s * 0.045, dim)


def _draw_scroll(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.26, s * 0.20, s * 0.74, s * 0.80), bright, w(s))
    dot(d, s * 0.74, s * 0.20, s * 0.10, dim)  # rolled ends poke past the sheet
    dot(d, s * 0.26, s * 0.80, s * 0.10, dim)
    line(d, [(s * 0.36, s * 0.50), (s * 0.64, s * 0.50)], dim, w(s, 0.07))


def _draw_snake(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    pts = [(0.86, 0.22), (0.36, 0.22), (0.36, 0.50), (0.68, 0.50), (0.68, 0.78), (0.26, 0.78)]
    line(d, [(s * x, s * y) for x, y in pts], bright, w(s, 0.14))
    dot(d, s * 0.22, s * 0.78, s * 0.10, bright)
    line(d, [(s * 0.12, s * 0.78), (s * 0.03, s * 0.72)], dim, w(s, 0.06))  # forked tongue
    line(d, [(s * 0.12, s * 0.78), (s * 0.03, s * 0.84)], dim, w(s, 0.06))


def _draw_stairs_down(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.10, s * 0.10, s * 0.38, s * 0.38), dim)  # the doorway you came in by
    steps = [
        (0.10, 0.42),
        (0.38, 0.42),
        (0.38, 0.62),
        (0.64, 0.62),
        (0.64, 0.80),
        (0.92, 0.80),
        (0.92, 0.92),
        (0.10, 0.92),
    ]
    poly(d, [(s * x, s * y) for x, y in steps], bright)


def _draw_swap_arrows(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    lw = w(s, 0.1)
    line(d, [(s * 0.10, s * 0.32), (s * 0.66, s * 0.32)], bright, lw)
    poly(d, [(s * 0.64, s * 0.20), (s * 0.90, s * 0.32), (s * 0.64, s * 0.44)], bright)
    line(d, [(s * 0.34, s * 0.68), (s * 0.90, s * 0.68)], dim, lw)
    poly(d, [(s * 0.36, s * 0.56), (s * 0.10, s * 0.68), (s * 0.36, s * 0.80)], dim)


def _draw_tetromino(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    for x0, y0 in ((0.38, 0.26), (0.62, 0.26), (0.14, 0.50), (0.38, 0.50)):  # S-piece
        box = (s * x0, s * y0, s * (x0 + 0.24), s * (y0 + 0.24))
        d.rectangle(box, fill=(*bright, A), outline=(*dim, A), width=w(s, 0.05))


def _draw_tile_2x2(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.07)
    for i, (x0, y0) in enumerate(((0.10, 0.10), (0.54, 0.10), (0.10, 0.54), (0.54, 0.54))):
        box = (s * x0, s * y0, s * (x0 + 0.36), s * (y0 + 0.36))
        if i == 1:  # the freshly-merged tile
            d.rounded_rectangle(box, radius=s * 0.06, fill=(*bright, A))
        else:
            d.rounded_rectangle(box, radius=s * 0.06, outline=(*dim, A), width=stroke)


DRAWERS: dict[str, Drawer] = {
    "angled-arrow": _draw_angled_arrow,
    "barcode": _draw_barcode,
    "bat-wings": _draw_bat_wings,
    "braces": _draw_braces,
    "buggy": _draw_buggy,
    "camera": _draw_camera,
    "coin-stack": _draw_coin_stack,
    "diamond-v": _draw_diamond_v,
    "digital-rain": _draw_digital_rain,
    "doc-lines": _draw_doc_lines,
    "flag": _draw_flag,
    "hexagon": _draw_hexagon,
    "ibeam": _draw_ibeam,
    "invader": _draw_invader,
    "locomotive": _draw_locomotive,
    "magnifier": _draw_magnifier,
    "pac-wedge": _draw_pac_wedge,
    "pencil": _draw_pencil,
    "prompt-chevrons": _draw_prompt_chevrons,
    "qr-grid": _draw_qr_grid,
    "scroll": _draw_scroll,
    "snake": _draw_snake,
    "stairs-down": _draw_stairs_down,
    "swap-arrows": _draw_swap_arrows,
    "tetromino": _draw_tetromino,
    "tile-2x2": _draw_tile_2x2,
}
