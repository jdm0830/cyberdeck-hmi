# CyberDeck framebuffer HMI — glyphs for the UI chrome

"""The top-level glyphs: Explore category tiles, Settings, Controls, Net Modes, Power.

These sit on the screens the user passes through constantly, so they are drawn
flatter and fatter than the tool glyphs — two or three shapes that reach the
edges of the box. A motif that needs a fourth detail stroke to be readable is
the wrong motif at 16px.

Radial glyphs step through :data:`_RAYS` rather than importing ``math``; the
handful of cosines a sunburst needs are cheaper as a table than as a dependency.
"""

from __future__ import annotations

from PIL import ImageDraw

from src.fb.glyphs._util import RGB, A, Drawer, arc, dot, line, poly, rect, ring, w

#: Unit vectors every 22.5°, clockwise from 3 o'clock (Pillow's angle sense).
_RAYS = (
    (1.000, 0.000),
    (0.924, 0.383),
    (0.707, 0.707),
    (0.383, 0.924),
    (0.000, 1.000),
    (-0.383, 0.924),
    (-0.707, 0.707),
    (-0.924, 0.383),
    (-1.000, 0.000),
    (-0.924, -0.383),
    (-0.707, -0.707),
    (-0.383, -0.924),
    (0.000, -1.000),
    (0.383, -0.924),
    (0.707, -0.707),
    (0.924, -0.383),
)

#: Every 45° — sunbursts and gear-ish rings.
_OCT = _RAYS[::2]


# --- Explore category tiles -------------------------------------------------


def _draw_crosshair(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    c, stroke = s / 2, w(s, 0.1)
    ring(d, c, c, s * 0.32, dim, stroke)
    for dx, dy in _OCT[::2]:  # spokes run from the box edge to inside the ring
        line(
            d,
            [(c + dx * s * 0.48, c + dy * s * 0.48), (c + dx * s * 0.16, c + dy * s * 0.16)],
            bright,
            stroke,
        )
    dot(d, c, c, s * 0.07, bright)


def _draw_burst(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    c = s / 2
    star = [
        (c + dx * s * (0.48 if i % 2 == 0 else 0.20), c + dy * s * (0.48 if i % 2 == 0 else 0.20))
        for i, (dx, dy) in enumerate(_RAYS)
    ]
    poly(d, star, bright)
    dot(d, c, c, s * 0.11, dim)


def _draw_toolbox(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.11)
    arc(d, s * 0.5, s * 0.36, s * 0.16, 180, 360, dim, stroke)
    poly(
        d,
        [(s * 0.06, s * 0.50), (s * 0.94, s * 0.50), (s * 0.80, s * 0.34), (s * 0.20, s * 0.34)],
        dim,
    )
    rect(d, (s * 0.10, s * 0.50, s * 0.90, s * 0.88), bright)
    line(d, [(s * 0.5, s * 0.52), (s * 0.5, s * 0.68)], dim, stroke)


def _draw_key(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.12)
    ring(d, s * 0.28, s * 0.46, s * 0.22, bright, stroke)
    line(d, [(s * 0.46, s * 0.46), (s * 0.96, s * 0.46)], bright, stroke)
    for x in (0.68, 0.90):
        line(d, [(s * x, s * 0.46), (s * x, s * 0.78)], dim, w(s, 0.1))


def _draw_microscope(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.13)
    line(d, [(s * 0.74, s * 0.22), (s * 0.74, s * 0.84)], dim, stroke)
    line(d, [(s * 0.14, s * 0.64), (s * 0.74, s * 0.64)], dim, stroke)
    line(d, [(s * 0.72, s * 0.14), (s * 0.34, s * 0.50)], bright, w(s, 0.19))
    line(d, [(s * 0.06, s * 0.90), (s * 0.94, s * 0.90)], bright, w(s, 0.14))


def _draw_gamepad(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # Body and grip lobes are one silhouette in dim; only the controls are bright.
    d.rounded_rectangle((s * 0.02, s * 0.30, s * 0.98, s * 0.70), radius=s * 0.16, fill=(*dim, A))
    dot(d, s * 0.20, s * 0.64, s * 0.18, dim)
    dot(d, s * 0.80, s * 0.64, s * 0.18, dim)
    stroke = w(s, 0.1)
    line(d, [(s * 0.14, s * 0.48), (s * 0.40, s * 0.48)], bright, stroke)
    line(d, [(s * 0.27, s * 0.35), (s * 0.27, s * 0.61)], bright, stroke)
    dot(d, s * 0.66, s * 0.42, s * 0.09, bright)
    dot(d, s * 0.80, s * 0.56, s * 0.09, bright)


def _draw_book(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # Open, not closed: a closed cover is a bare rectangle at this size and
    # collides with the monitor and keyboard tiles. Two splayed pages read.
    poly(
        d,
        [(s * 0.02, s * 0.20), (s * 0.46, s * 0.32), (s * 0.46, s * 0.88), (s * 0.02, s * 0.76)],
        bright,
    )
    poly(
        d,
        [(s * 0.98, s * 0.20), (s * 0.54, s * 0.32), (s * 0.54, s * 0.88), (s * 0.98, s * 0.76)],
        bright,
    )
    rect(d, (s * 0.42, s * 0.28, s * 0.58, s * 0.92), dim)


def _draw_monitor(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    d.rounded_rectangle(
        (s * 0.06, s * 0.10, s * 0.94, s * 0.62),
        radius=s * 0.08,
        fill=(*dim, A),
        outline=(*bright, A),
        width=w(s, 0.11),
    )
    line(d, [(s * 0.5, s * 0.62), (s * 0.5, s * 0.80)], bright, w(s, 0.14))
    line(d, [(s * 0.22, s * 0.88), (s * 0.78, s * 0.88)], dim, w(s, 0.12))


# --- Settings ---------------------------------------------------------------


def _draw_sun(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    c, stroke = s / 2, w(s, 0.12)
    dot(d, c, c, s * 0.28, bright)
    for dx, dy in _OCT:
        line(
            d,
            [(c + dx * s * 0.36, c + dy * s * 0.36), (c + dx * s * 0.5, c + dy * s * 0.5)],
            dim,
            stroke,
        )


def _draw_palette(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # The thumb hole is a bright rim around the blob's own colour — a punched
    # hole would have to know the tile colour, which a drawer never does. The
    # board stays a wide unoutlined oval; outlining it turns the tile into a globe.
    d.ellipse((s * 0.02, s * 0.16, s * 0.98, s * 0.86), fill=(*dim, A))
    ring(d, s * 0.26, s * 0.60, s * 0.14, bright, w(s, 0.09))
    for x, y in ((0.46, 0.32), (0.74, 0.40), (0.56, 0.62)):
        dot(d, s * x, s * y, s * 0.1, bright)


def _draw_shield(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    poly(
        d,
        [
            (s * 0.12, s * 0.10),
            (s * 0.88, s * 0.10),
            (s * 0.88, s * 0.50),
            (s * 0.5, s * 0.94),
            (s * 0.12, s * 0.50),
        ],
        bright,
    )
    dot(d, s * 0.5, s * 0.36, s * 0.13, dim)
    line(d, [(s * 0.5, s * 0.40), (s * 0.5, s * 0.66)], dim, w(s, 0.09))


def _draw_keyboard(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # Key size and row pitch are tuned so the two rows still leave a blank pixel
    # row between them on the 22px grid; any fatter and the grid fuses into bars.
    d.rounded_rectangle(
        (s * 0.02, s * 0.16, s * 0.98, s * 0.88),
        radius=s * 0.1,
        outline=(*bright, A),
        width=w(s, 0.08),
    )
    k = s * 0.045
    for row in (0.34, 0.50):
        for x in (0.21, 0.41, 0.61, 0.81):
            rect(d, (s * x - k, s * row - k, s * x + k, s * row + k), bright)
    d.rounded_rectangle((s * 0.26, s * 0.63, s * 0.74, s * 0.72), radius=s * 0.03, fill=(*dim, A))


def _draw_moon(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # Two overlapping discs: the dim one is the shadow that bites the crescent.
    dot(d, s * 0.46, s * 0.52, s * 0.46, bright)
    dot(d, s * 0.66, s * 0.40, s * 0.42, dim)


# --- Controls ---------------------------------------------------------------


def _draw_plane(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    wings = [
        (s * 0.5, s * 0.28),
        (s * 0.02, s * 0.62),
        (s * 0.02, s * 0.76),
        (s * 0.5, s * 0.54),
        (s * 0.98, s * 0.76),
        (s * 0.98, s * 0.62),
    ]
    tail = [
        (s * 0.5, s * 0.66),
        (s * 0.22, s * 0.84),
        (s * 0.22, s * 0.97),
        (s * 0.5, s * 0.82),
        (s * 0.78, s * 0.97),
        (s * 0.78, s * 0.84),
    ]
    poly(d, wings, dim)
    poly(d, tail, dim)
    poly(
        d,
        [
            (s * 0.5, s * 0.02),
            (s * 0.62, s * 0.26),
            (s * 0.62, s * 0.92),
            (s * 0.38, s * 0.92),
            (s * 0.38, s * 0.26),
        ],
        bright,
    )


def _draw_speaker(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.04, s * 0.36, s * 0.30, s * 0.64), bright)
    poly(
        d,
        [(s * 0.30, s * 0.38), (s * 0.54, s * 0.10), (s * 0.54, s * 0.90), (s * 0.30, s * 0.62)],
        bright,
    )
    for r in (0.22, 0.38):
        arc(d, s * 0.56, s * 0.50, s * r, 300, 60, dim, w(s, 0.11))


# --- Net Modes --------------------------------------------------------------


def _draw_hotspot(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # The mast is what keeps this from reading as the status-bar wifi fan.
    cx, base, stroke = s * 0.5, s * 0.70, w(s, 0.13)
    arc(d, cx, base, s * 0.30, 212, 328, dim, stroke)
    arc(d, cx, base, s * 0.48, 212, 328, dim, stroke)
    line(d, [(cx, base), (cx, s * 0.98)], bright, stroke)
    dot(d, cx, base, s * 0.13, bright)


def _draw_bridge(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # The deck sits clear above the arch crown; closer and the two fuse into
    # one blob that reads as an awning rather than a span.
    stroke = w(s, 0.12)
    arc(d, s * 0.5, s * 0.94, s * 0.36, 180, 360, bright, stroke)
    for x in (0.14, 0.86):
        line(d, [(s * x, s * 0.34), (s * x, s * 0.96)], bright, stroke)
    line(d, [(s * 0.02, s * 0.32), (s * 0.98, s * 0.32)], dim, w(s, 0.13))


def _draw_stop(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    d.rounded_rectangle(
        (s * 0.06, s * 0.06, s * 0.94, s * 0.94), radius=s * 0.2, outline=(*dim, A), width=w(s, 0.1)
    )
    d.rounded_rectangle(
        (s * 0.28, s * 0.28, s * 0.72, s * 0.72), radius=s * 0.08, fill=(*bright, A)
    )


# --- Power ------------------------------------------------------------------


def _draw_reboot(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    c, cy, r = s / 2, s * 0.54, s * 0.36
    arc(d, c, cy, r, 330, 270, bright, w(s, 0.14))
    tip_y = cy - r  # the arc ends at 12 o'clock travelling clockwise
    poly(
        d,
        [(c + s * 0.20, tip_y), (c - s * 0.06, tip_y - s * 0.17), (c - s * 0.06, tip_y + s * 0.17)],
        dim,
    )


DRAWERS: dict[str, Drawer] = {
    "crosshair": _draw_crosshair,
    "burst": _draw_burst,
    "toolbox": _draw_toolbox,
    "key": _draw_key,
    "microscope": _draw_microscope,
    "gamepad": _draw_gamepad,
    "book": _draw_book,
    "monitor": _draw_monitor,
    "sun": _draw_sun,
    "palette": _draw_palette,
    "shield": _draw_shield,
    "keyboard": _draw_keyboard,
    "moon": _draw_moon,
    "plane": _draw_plane,
    "speaker": _draw_speaker,
    "hotspot": _draw_hotspot,
    "bridge": _draw_bridge,
    "stop": _draw_stop,
    "reboot": _draw_reboot,
}
