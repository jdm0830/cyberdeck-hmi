# CyberDeck framebuffer HMI — offensive-tooling glyph drawers

"""Glyphs for the Web, Passwords, Exploitation, Reversing and Forensics families.

Each drawer fills the ``s x s`` icon grid two-tone: ``bright`` is the subject,
``dim`` the secondary detail (grids, tracks, the tool laid over the subject).
Several families share a motif on purpose — a ``#`` for password hashing, a
magnifier for scanners, a lightning bolt for crackers — so siblings are told
apart by what sits over that motif, not by the motif itself.
"""

from __future__ import annotations

import math

from PIL import ImageDraw

from src.fb.glyphs._util import (
    RGB,
    A,
    Drawer,
    arc,
    dot,
    line,
    magnifier,
    poly,
    rect,
    ring,
    w,
)


def _draw_battering_ram(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    line(d, [(0.84 * s, 0.12 * s), (0.84 * s, 0.88 * s)], dim, w(s, 0.12))  # the door
    rect(d, (0.06 * s, 0.4 * s, 0.56 * s, 0.6 * s), bright)  # ram beam
    poly(d, [(0.54 * s, 0.32 * s), (0.54 * s, 0.68 * s), (0.8 * s, 0.5 * s)], bright)  # iron cap


def _draw_bug(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    leg = w(s, 0.08)
    for ly in (0.44, 0.58, 0.72):  # legs first so the body hides their roots
        line(d, [(0.34 * s, ly * s), (0.14 * s, (ly + 0.06) * s)], dim, leg)
        line(d, [(0.66 * s, ly * s), (0.86 * s, (ly + 0.06) * s)], dim, leg)
    line(d, [(0.42 * s, 0.3 * s), (0.34 * s, 0.14 * s)], dim, leg)  # antennae
    line(d, [(0.58 * s, 0.3 * s), (0.66 * s, 0.14 * s)], dim, leg)
    cx, cy = 0.5 * s, 0.56 * s
    d.ellipse((cx - 0.2 * s, cy - 0.28 * s, cx + 0.2 * s, cy + 0.28 * s), fill=(*bright, A))
    line(d, [(cx, 0.32 * s), (cx, 0.8 * s)], dim, w(s, 0.06))  # carapace split


def _draw_carve_scissors(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    for x0 in (0.08, 0.32, 0.56, 0.8):  # dashed cut line behind the blades
        line(d, [(x0 * s, 0.5 * s), ((x0 + 0.12) * s, 0.5 * s)], dim, w(s, 0.08))
    blade = w(s, 0.09)
    line(d, [(0.3 * s, 0.74 * s), (0.66 * s, 0.2 * s)], bright, blade)
    line(d, [(0.62 * s, 0.74 * s), (0.32 * s, 0.2 * s)], bright, blade)
    ring(d, 0.3 * s, 0.76 * s, 0.12 * s, bright, blade)  # finger holes
    ring(d, 0.62 * s, 0.76 * s, 0.12 * s, bright, blade)


def _draw_chip_arrow(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    pin = w(s, 0.09)
    for py in (0.4, 0.52, 0.64):
        line(d, [(0.3 * s, py * s), (0.18 * s, py * s)], dim, pin)
        line(d, [(0.7 * s, py * s), (0.82 * s, py * s)], dim, pin)
    rect(d, (0.3 * s, 0.32 * s, 0.7 * s, 0.72 * s), bright, w(s, 0.09))  # chip body
    line(d, [(0.5 * s, 0.12 * s), (0.5 * s, 0.82 * s)], bright, w(s, 0.1))  # arrow through it
    poly(d, [(0.38 * s, 0.72 * s), (0.62 * s, 0.72 * s), (0.5 * s, 0.9 * s)], bright)


def _draw_db_inject(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.09)
    d.ellipse((0.28 * s, 0.36 * s, 0.72 * s, 0.5 * s), outline=(*bright, A), width=stroke)
    line(d, [(0.28 * s, 0.43 * s), (0.28 * s, 0.74 * s)], bright, stroke)
    line(d, [(0.72 * s, 0.43 * s), (0.72 * s, 0.74 * s)], bright, stroke)
    d.arc((0.28 * s, 0.67 * s, 0.72 * s, 0.81 * s), 0, 180, fill=(*bright, A), width=stroke)
    d.arc((0.28 * s, 0.5 * s, 0.72 * s, 0.62 * s), 0, 180, fill=(*dim, A), width=w(s, 0.07))  # band
    needle = w(s, 0.07)
    line(d, [(0.72 * s, 0.1 * s), (0.5 * s, 0.46 * s)], bright, needle)  # injecting needle
    line(d, [(0.64 * s, 0.06 * s), (0.8 * s, 0.14 * s)], dim, needle)  # plunger head


def _draw_disk_clone(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.09)
    for cy in (0.24, 0.6):  # two stacked drives
        d.ellipse(
            (0.16 * s, (cy - 0.06) * s, 0.64 * s, (cy + 0.06) * s),
            outline=(*bright, A),
            width=stroke,
        )
        line(d, [(0.16 * s, cy * s), (0.16 * s, (cy + 0.12) * s)], bright, stroke)
        line(d, [(0.64 * s, cy * s), (0.64 * s, (cy + 0.12) * s)], bright, stroke)
        d.arc(
            (0.16 * s, (cy + 0.06) * s, 0.64 * s, (cy + 0.18) * s),
            0,
            180,
            fill=(*bright, A),
            width=stroke,
        )
    arc(d, 0.78 * s, 0.42 * s, 0.2 * s, 270, 90, dim, w(s, 0.09))  # sweep upper -> lower
    poly(d, [(0.69 * s, 0.55 * s), (0.87 * s, 0.55 * s), (0.78 * s, 0.66 * s)], dim)


def _draw_disk_wrench(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    ring(d, 0.5 * s, 0.5 * s, 0.32 * s, dim, w(s, 0.09))  # platter behind
    dot(d, 0.5 * s, 0.5 * s, 0.05 * s, dim)  # spindle hub
    line(d, [(0.2 * s, 0.82 * s), (0.54 * s, 0.48 * s)], bright, w(s, 0.13))  # spanner handle
    ring(d, 0.63 * s, 0.39 * s, 0.13 * s, bright, w(s, 0.1))  # box-end head


def _draw_doc_arrow(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.09)
    line(
        d,
        [
            (0.14 * s, 0.14 * s),
            (0.42 * s, 0.14 * s),
            (0.56 * s, 0.28 * s),
            (0.56 * s, 0.86 * s),
            (0.14 * s, 0.86 * s),
            (0.14 * s, 0.14 * s),
        ],
        bright,
        stroke,
    )
    line(
        d, [(0.42 * s, 0.14 * s), (0.42 * s, 0.28 * s), (0.56 * s, 0.28 * s)], dim, w(s, 0.07)
    )  # fold
    for ty in (0.56, 0.7):
        line(d, [(0.22 * s, ty * s), (0.48 * s, ty * s)], dim, w(s, 0.07))
    line(d, [(0.4 * s, 0.4 * s), (0.84 * s, 0.4 * s)], bright, stroke)  # word list leaving
    poly(d, [(0.78 * s, 0.32 * s), (0.78 * s, 0.48 * s), (0.92 * s, 0.4 * s)], bright)


def _draw_fingerprint(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.09)
    cx, cy = 0.5 * s, 0.46 * s
    for i, r in enumerate((0.13, 0.22, 0.31, 0.4)):  # ridges, open at the bottom
        arc(d, cx, cy, r * s, 120, 60, bright if i % 2 == 0 else dim, stroke)
    line(d, [(cx, 0.34 * s), (cx, 0.5 * s)], bright, stroke)  # core ridge


def _draw_folder_tree(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    poly(
        d,
        [
            (0.1 * s, 0.3 * s),
            (0.24 * s, 0.3 * s),
            (0.3 * s, 0.24 * s),
            (0.44 * s, 0.24 * s),
            (0.44 * s, 0.72 * s),
            (0.1 * s, 0.72 * s),
        ],
        bright,
    )
    branch = w(s, 0.07)
    line(d, [(0.44 * s, 0.5 * s), (0.5 * s, 0.5 * s)], dim, branch)  # trunk out of the folder
    line(d, [(0.5 * s, 0.4 * s), (0.5 * s, 0.62 * s)], dim, branch)  # spine
    line(d, [(0.5 * s, 0.4 * s), (0.66 * s, 0.4 * s)], dim, branch)
    line(d, [(0.5 * s, 0.62 * s), (0.66 * s, 0.62 * s)], dim, branch)
    rect(d, (0.66 * s, 0.32 * s, 0.82 * s, 0.48 * s), dim, branch)  # discovered paths
    rect(d, (0.66 * s, 0.54 * s, 0.82 * s, 0.7 * s), dim, branch)


def _draw_funnel_list(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    poly(
        d,
        [
            (0.14 * s, 0.18 * s),
            (0.86 * s, 0.18 * s),
            (0.58 * s, 0.5 * s),
            (0.58 * s, 0.64 * s),
            (0.42 * s, 0.64 * s),
            (0.42 * s, 0.5 * s),
        ],
        bright,
    )
    for dx in (0.38, 0.5, 0.62):  # candidates dripping out the spout
        line(d, [(dx * s, 0.72 * s), (dx * s, 0.86 * s)], dim, w(s, 0.1))


def _draw_gadget_hop(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    for x0 in (0.08, 0.42, 0.76):
        rect(d, (x0 * s, 0.62 * s, (x0 + 0.16) * s, 0.78 * s), bright)  # gadgets
    hop = w(s, 0.08)
    arc(d, 0.33 * s, 0.62 * s, 0.17 * s, 180, 360, dim, hop)  # chained hops
    arc(d, 0.67 * s, 0.62 * s, 0.17 * s, 180, 360, dim, hop)
    poly(d, [(0.44 * s, 0.54 * s), (0.56 * s, 0.54 * s), (0.5 * s, 0.62 * s)], dim)
    poly(d, [(0.78 * s, 0.54 * s), (0.9 * s, 0.54 * s), (0.84 * s, 0.62 * s)], dim)


def _draw_globe_magnifier(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    ring(d, 0.42 * s, 0.42 * s, 0.3 * s, bright, w(s, 0.09))  # globe
    line(d, [(0.2 * s, 0.34 * s), (0.64 * s, 0.34 * s)], dim, w(s, 0.07))  # latitudes
    line(d, [(0.16 * s, 0.5 * s), (0.68 * s, 0.5 * s)], dim, w(s, 0.07))
    magnifier(d, s, dim, cx=0.66, cy=0.66, r=0.16)  # inspecting the site


def _draw_hash_bolt(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    grid = w(s, 0.09)
    for x0 in (0.34, 0.6):
        line(d, [(x0 * s, 0.16 * s), (x0 * s, 0.84 * s)], dim, grid)
    for y0 in (0.38, 0.6):
        line(d, [(0.16 * s, y0 * s), (0.82 * s, y0 * s)], dim, grid)
    line(
        d,
        [(0.58 * s, 0.14 * s), (0.42 * s, 0.5 * s), (0.56 * s, 0.5 * s), (0.4 * s, 0.86 * s)],
        bright,
        w(s, 0.1),
    )  # cracking bolt


def _draw_hash_magnifier(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    grid = w(s, 0.09)
    for x0 in (0.24, 0.46):
        line(d, [(x0 * s, 0.12 * s), (x0 * s, 0.66 * s)], bright, grid)
    for y0 in (0.28, 0.5):
        line(d, [(0.1 * s, y0 * s), (0.6 * s, y0 * s)], bright, grid)
    magnifier(d, s, dim, cx=0.66, cy=0.64, r=0.2)  # identifying the hash


def _draw_hash_query(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    grid = w(s, 0.09)
    for x0 in (0.2, 0.42):
        line(d, [(x0 * s, 0.3 * s), (x0 * s, 0.84 * s)], bright, grid)
    for y0 in (0.46, 0.68):
        line(d, [(0.08 * s, y0 * s), (0.56 * s, y0 * s)], bright, grid)
    q = w(s, 0.08)
    arc(d, 0.66 * s, 0.3 * s, 0.13 * s, 165, 30, dim, q)  # question hook
    line(d, [(0.75 * s, 0.38 * s), (0.66 * s, 0.48 * s)], dim, q)  # tail to centre
    dot(d, 0.66 * s, 0.58 * s, 0.05 * s, dim)


def _draw_hex_cube(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    cx, cy, r = 0.5 * s, 0.5 * s, 0.4 * s
    verts = [
        (cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))
        for a in range(30, 360, 60)
    ]
    line(d, [*verts, verts[0]], bright, w(s, 0.09))  # hexagon
    for a in (270, 30, 150):  # three spokes read as isometric cube faces
        vx = cx + r * math.cos(math.radians(a))
        vy = cy + r * math.sin(math.radians(a))
        line(d, [(cx, cy), (vx, vy)], dim, w(s, 0.08))


def _draw_hydra_heads(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (0.24 * s, 0.78 * s, 0.76 * s, 0.88 * s), dim)  # shared body
    neck = w(s, 0.09)
    necks = [
        [(0.34 * s, 0.8 * s), (0.26 * s, 0.6 * s), (0.34 * s, 0.4 * s), (0.24 * s, 0.24 * s)],
        [(0.5 * s, 0.8 * s), (0.44 * s, 0.58 * s), (0.56 * s, 0.4 * s), (0.5 * s, 0.2 * s)],
        [(0.66 * s, 0.8 * s), (0.74 * s, 0.6 * s), (0.66 * s, 0.4 * s), (0.76 * s, 0.24 * s)],
    ]
    for pts in necks:
        line(d, pts, bright, neck)
        dot(d, pts[-1][0], pts[-1][1], 0.07 * s, bright)


def _draw_key_broken(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    ring(d, 0.28 * s, 0.3 * s, 0.15 * s, bright, w(s, 0.1))  # bow
    shaft = w(s, 0.11)
    line(d, [(0.38 * s, 0.4 * s), (0.82 * s, 0.82 * s)], bright, shaft)
    line(d, [(0.72 * s, 0.68 * s), (0.82 * s, 0.6 * s)], bright, w(s, 0.1))  # bit teeth
    line(d, [(0.82 * s, 0.82 * s), (0.9 * s, 0.74 * s)], bright, w(s, 0.1))
    line(
        d,
        [(0.5 * s, 0.66 * s), (0.62 * s, 0.52 * s), (0.64 * s, 0.66 * s), (0.76 * s, 0.52 * s)],
        dim,
        w(s, 0.07),
    )  # fracture across the shaft


def _draw_photo_lock(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (0.1 * s, 0.16 * s, 0.7 * s, 0.7 * s), bright, w(s, 0.09))  # photo
    poly(
        d,
        [
            (0.16 * s, 0.64 * s),
            (0.34 * s, 0.4 * s),
            (0.46 * s, 0.54 * s),
            (0.56 * s, 0.42 * s),
            (0.64 * s, 0.64 * s),
        ],
        bright,
    )  # hidden picture
    arc(d, 0.72 * s, 0.66 * s, 0.1 * s, 180, 360, dim, w(s, 0.08))  # padlock shackle
    rect(d, (0.6 * s, 0.66 * s, 0.84 * s, 0.88 * s), dim)  # padlock body


def _draw_photo_meta(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (0.12 * s, 0.18 * s, 0.82 * s, 0.72 * s), bright, w(s, 0.09))  # photo
    poly(
        d,
        [
            (0.18 * s, 0.66 * s),
            (0.36 * s, 0.42 * s),
            (0.5 * s, 0.58 * s),
            (0.62 * s, 0.46 * s),
            (0.76 * s, 0.66 * s),
        ],
        bright,
    )  # scene
    dot(d, 0.64 * s, 0.32 * s, 0.06 * s, dim)  # sun
    poly(
        d,
        [
            (0.62 * s, 0.74 * s),
            (0.86 * s, 0.74 * s),
            (0.86 * s, 0.9 * s),
            (0.62 * s, 0.9 * s),
            (0.56 * s, 0.82 * s),
        ],
        dim,
    )  # metadata tag
    dot(d, 0.66 * s, 0.82 * s, 0.03 * s, bright)  # tag eyelet


def _draw_prompt_needle(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (0.1 * s, 0.2 * s, 0.9 * s, 0.8 * s), bright, w(s, 0.09))  # terminal
    line(
        d, [(0.2 * s, 0.34 * s), (0.3 * s, 0.42 * s), (0.2 * s, 0.5 * s)], dim, w(s, 0.09)
    )  # prompt
    line(d, [(0.36 * s, 0.5 * s), (0.46 * s, 0.5 * s)], dim, w(s, 0.09))  # cursor
    line(d, [(0.66 * s, 0.16 * s), (0.66 * s, 0.62 * s)], bright, w(s, 0.08))  # injected needle
    poly(d, [(0.58 * s, 0.56 * s), (0.74 * s, 0.56 * s), (0.66 * s, 0.72 * s)], bright)


def _draw_scalpel_blade(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    poly(
        d,
        [(0.4 * s, 0.48 * s), (0.66 * s, 0.16 * s), (0.82 * s, 0.28 * s), (0.52 * s, 0.56 * s)],
        bright,
    )  # blade
    line(d, [(0.5 * s, 0.5 * s), (0.6 * s, 0.4 * s)], dim, w(s, 0.06))  # cutting-edge notch
    line(d, [(0.46 * s, 0.5 * s), (0.16 * s, 0.84 * s)], dim, w(s, 0.11))  # handle


def _draw_search_exploit(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    magnifier(d, s, bright, cx=0.44, cy=0.42, r=0.26)
    cx, cy = 0.44 * s, 0.42 * s
    for a in range(0, 360, 60):  # exploit spark inside the lens
        x = cx + 0.14 * s * math.cos(math.radians(a))
        y = cy + 0.14 * s * math.sin(math.radians(a))
        line(d, [(cx, cy), (x, y)], dim, w(s, 0.07))


def _draw_shield_scan(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    shield = [
        (0.5 * s, 0.1 * s),
        (0.84 * s, 0.24 * s),
        (0.84 * s, 0.52 * s),
        (0.5 * s, 0.9 * s),
        (0.16 * s, 0.52 * s),
        (0.16 * s, 0.24 * s),
    ]
    poly(
        d, [(0.16 * s, 0.5 * s), (0.84 * s, 0.5 * s), (0.5 * s, 0.9 * s)], dim
    )  # unscanned lower half
    line(d, [*shield, shield[0]], bright, w(s, 0.09))
    for sy in (0.28, 0.38, 0.48):  # scan lines
        line(d, [(0.28 * s, sy * s), (0.72 * s, sy * s)], bright, w(s, 0.07))


def _draw_sig_scan(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (0.1 * s, 0.4 * s, 0.9 * s, 0.58 * s), dim, w(s, 0.08))  # firmware blob
    for x0 in (0.26, 0.42, 0.58, 0.74):
        line(d, [(x0 * s, 0.4 * s), (x0 * s, 0.58 * s)], dim, w(s, 0.07))  # section splits
    rect(d, (0.42 * s, 0.4 * s, 0.58 * s, 0.58 * s), bright)  # matched signature
    poly(
        d, [(0.44 * s, 0.72 * s), (0.5 * s, 0.62 * s), (0.56 * s, 0.72 * s)], bright
    )  # marker caret


def _draw_snake_head(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    dot(d, 0.5 * s, 0.68 * s, 0.2 * s, bright)  # head
    dot(d, 0.42 * s, 0.66 * s, 0.035 * s, dim)  # eyes
    dot(d, 0.58 * s, 0.66 * s, 0.035 * s, dim)
    tend = w(s, 0.07)
    tendrils = [
        [(0.34 * s, 0.54 * s), (0.28 * s, 0.4 * s), (0.34 * s, 0.28 * s)],
        [(0.42 * s, 0.5 * s), (0.38 * s, 0.34 * s), (0.44 * s, 0.2 * s)],
        [(0.5 * s, 0.48 * s), (0.5 * s, 0.32 * s), (0.5 * s, 0.16 * s)],
        [(0.58 * s, 0.5 * s), (0.62 * s, 0.34 * s), (0.56 * s, 0.2 * s)],
        [(0.66 * s, 0.54 * s), (0.72 * s, 0.4 * s), (0.66 * s, 0.28 * s)],
    ]
    for pts in tendrils:  # the parallel-attack snakes
        line(d, pts, dim, tend)


def _draw_step_trace(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    ax = w(s, 0.06)
    for ay in (0.16, 0.34, 0.52, 0.7):  # dotted axes behind
        line(d, [(0.12 * s, ay * s), (0.12 * s, (ay + 0.08) * s)], dim, ax)
    for axx in (0.2, 0.38, 0.56, 0.74):
        line(d, [(axx * s, 0.86 * s), ((axx + 0.08) * s, 0.86 * s)], dim, ax)
    line(
        d,
        [
            (0.2 * s, 0.24 * s),
            (0.4 * s, 0.24 * s),
            (0.4 * s, 0.44 * s),
            (0.6 * s, 0.44 * s),
            (0.6 * s, 0.64 * s),
            (0.8 * s, 0.64 * s),
        ],
        bright,
        w(s, 0.1),
    )  # each syscall a step down
    poly(d, [(0.72 * s, 0.58 * s), (0.72 * s, 0.7 * s), (0.86 * s, 0.64 * s)], bright)


def _draw_wildcard_burst(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    br = w(s, 0.1)
    line(
        d,
        [(0.24 * s, 0.16 * s), (0.14 * s, 0.16 * s), (0.14 * s, 0.84 * s), (0.24 * s, 0.84 * s)],
        dim,
        br,
    )
    line(
        d,
        [(0.76 * s, 0.16 * s), (0.86 * s, 0.16 * s), (0.86 * s, 0.84 * s), (0.76 * s, 0.84 * s)],
        dim,
        br,
    )
    cx, cy, r = 0.5 * s, 0.5 * s, 0.22 * s
    for a in range(0, 180, 60):  # three diameters -> a six-spoke wildcard
        dx, dy = r * math.cos(math.radians(a)), r * math.sin(math.radians(a))
        line(d, [(cx - dx, cy - dy), (cx + dx, cy + dy)], bright, w(s, 0.1))


def _draw_wordlist_bolt(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    for by in (0.26, 0.5, 0.74):
        line(d, [(0.16 * s, by * s), (0.66 * s, by * s)], dim, w(s, 0.11))  # word rows
    line(
        d,
        [(0.74 * s, 0.14 * s), (0.5 * s, 0.5 * s), (0.64 * s, 0.5 * s), (0.4 * s, 0.88 * s)],
        bright,
        w(s, 0.1),
    )  # fuzzing bolt


DRAWERS: dict[str, Drawer] = {
    "battering-ram": _draw_battering_ram,
    "bug": _draw_bug,
    "carve-scissors": _draw_carve_scissors,
    "chip-arrow": _draw_chip_arrow,
    "db-inject": _draw_db_inject,
    "disk-clone": _draw_disk_clone,
    "disk-wrench": _draw_disk_wrench,
    "doc-arrow": _draw_doc_arrow,
    "fingerprint": _draw_fingerprint,
    "folder-tree": _draw_folder_tree,
    "funnel-list": _draw_funnel_list,
    "gadget-hop": _draw_gadget_hop,
    "globe-magnifier": _draw_globe_magnifier,
    "hash-bolt": _draw_hash_bolt,
    "hash-magnifier": _draw_hash_magnifier,
    "hash-query": _draw_hash_query,
    "hex-cube": _draw_hex_cube,
    "hydra-heads": _draw_hydra_heads,
    "key-broken": _draw_key_broken,
    "photo-lock": _draw_photo_lock,
    "photo-meta": _draw_photo_meta,
    "prompt-needle": _draw_prompt_needle,
    "scalpel-blade": _draw_scalpel_blade,
    "search-exploit": _draw_search_exploit,
    "shield-scan": _draw_shield_scan,
    "sig-scan": _draw_sig_scan,
    "snake-head": _draw_snake_head,
    "step-trace": _draw_step_trace,
    "wildcard-burst": _draw_wildcard_burst,
    "wordlist-bolt": _draw_wordlist_bolt,
}
