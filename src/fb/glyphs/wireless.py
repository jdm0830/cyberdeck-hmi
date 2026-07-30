# CyberDeck framebuffer HMI — glyphs for the wireless tool families

"""Drawers for the Wi-Fi, Bluetooth, radio/SDR and GPS tools.

Half this family is "waves leaving a source", so the glyphs are pulled apart by
*silhouette* rather than by detail: the source shape carries the identity (a
mast, a lattice tower, a chip, a node, a dish) and the arcs are only the accent
on top of it. Anything that would read as a second fan of arcs at 16px is drawn
as something else instead.

``bright`` is the subject — the antenna, the trace, the lit key. ``dim`` carries
the ground it sits on: baselines, braces, enclosure fills and the waves already
in flight.
"""

from __future__ import annotations

from PIL import ImageDraw

from src.fb.glyphs._util import RGB, A, Drawer, arc, dot, line, poly, rect, ring, w


def _draw_antenna_mast(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.10)
    line(d, [(s * 0.32, s * 0.06), (s * 0.32, s * 0.80)], bright, stroke)
    for r in (0.24, 0.42):
        arc(d, s * 0.32, s * 0.24, s * r, 315, 45, dim, stroke)
    line(d, [(s * 0.12, s * 0.94), (s * 0.32, s * 0.78), (s * 0.52, s * 0.94)], bright, stroke)


def _draw_burst_x(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # each ray kinks once on its way out — the kink is what makes it read as a
    # burst rather than as a plain X
    stroke = w(s, 0.10)
    c = s / 2
    ray = ((0.13, 0.13), (0.30, 0.22), (0.24, 0.34), (0.42, 0.42))
    for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        line(d, [(c + sx * s * x, c + sy * s * y) for x, y in ray], bright, stroke)
    dot(d, c, c, s * 0.18, dim)
    dot(d, c, c, s * 0.10, bright)


def _draw_chip_radio(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.09)
    body = (s * 0.26, s * 0.46, s * 0.74, s * 0.88)
    rect(d, body, dim)
    rect(d, body, bright, stroke)
    for y in (0.60, 0.78):
        line(d, [(s * 0.04, s * y), (s * 0.26, s * y)], dim, w(s, 0.11))
        line(d, [(s * 0.74, s * y), (s * 0.96, s * y)], dim, w(s, 0.11))
    # the crest is deliberately narrower than the chip — an arc spanning its top
    # corners reads as a handle rather than as a wave
    arc(d, s * 0.50, s * 0.50, s * 0.30, 236, 304, bright, stroke)


def _draw_crosshair_auto(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # broken ring (still hunting) with the ticks poking through its two gaps
    stroke = w(s, 0.10)
    c = s / 2
    for start in (20, 200):
        arc(d, c, c, s * 0.28, start, start + 120, dim, stroke)
    for sx, sy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        line(
            d,
            [(c + sx * s * 0.36, c + sy * s * 0.36), (c + sx * s * 0.48, c + sy * s * 0.48)],
            bright,
            stroke,
        )
    dot(d, c, c, s * 0.12, bright)


def _draw_crosshair_fix(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.10)
    c = s / 2
    ring(d, c, c, s * 0.30, dim, stroke)
    line(d, [(s * 0.04, c), (s * 0.96, c)], bright, stroke)
    line(d, [(c, s * 0.04), (c, s * 0.96)], bright, stroke)
    dot(d, c, c, s * 0.13, bright)


def _draw_dongle_stick(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.09)
    body = (s * 0.26, s * 0.46, s * 0.82, s * 0.80)
    rect(d, body, dim)
    rect(d, body, bright, stroke)
    rect(d, (s * 0.04, s * 0.54, s * 0.26, s * 0.72), bright)
    line(d, [(s * 0.68, s * 0.46), (s * 0.86, s * 0.08)], bright, stroke)


def _draw_key_crack(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # the shaft is drawn as two pieces so the crack is a real gap, not an
    # overlay that would smear into the shaft at 16px
    stroke = w(s, 0.11)
    ring(d, s * 0.22, s * 0.50, s * 0.19, bright, stroke)
    line(d, [(s * 0.41, s * 0.50), (s * 0.54, s * 0.50)], bright, stroke)
    line(d, [(s * 0.72, s * 0.50), (s * 0.96, s * 0.50)], bright, stroke)
    for x in (0.78, 0.92):
        line(d, [(s * x, s * 0.50), (s * x, s * 0.74)], bright, stroke)
    line(
        d,
        [
            (s * 0.60, s * 0.10),
            (s * 0.70, s * 0.34),
            (s * 0.58, s * 0.56),
            (s * 0.68, s * 0.90),
        ],
        dim,
        stroke,
    )


def _draw_list_tree(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.09)
    spine = s * 0.14
    line(d, [(spine, s * 0.12), (spine, s * 0.82)], dim, stroke)
    half = s * 0.11
    for y in (0.18, 0.50, 0.82):
        line(d, [(spine, s * y), (s * 0.52, s * y)], dim, stroke)
        cx, cy = s * 0.68, s * y
        rect(d, (cx - half, cy - half, cx + half, cy + half), bright)


def _draw_pin_pad(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    half = s * 0.11
    for col, cx in enumerate((0.30, 0.70)):
        for row, cy in enumerate((0.18, 0.50, 0.82)):
            keyed = (col, row) == (1, 1)
            rect(
                d,
                (s * cx - half, s * cy - half, s * cx + half, s * cy + half),
                bright if keyed else dim,
            )


def _draw_pulse_check(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    base = s * 0.62
    line(d, [(s * 0.03, base), (s * 0.58, base)], dim, w(s, 0.07))
    line(
        d,
        [
            (s * 0.05, base),
            (s * 0.24, base),
            (s * 0.34, s * 0.12),
            (s * 0.44, base),
            (s * 0.56, base),
        ],
        bright,
        w(s, 0.10),
    )
    line(d, [(s * 0.64, s * 0.54), (s * 0.74, s * 0.72), (s * 0.96, s * 0.26)], bright, w(s, 0.10))


def _draw_radio_tower(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.10)
    apex = s * 0.44
    line(d, [(s * 0.20, s * 0.96), (s * 0.42, apex)], bright, stroke)
    line(d, [(s * 0.80, s * 0.96), (s * 0.58, apex)], bright, stroke)
    line(d, [(s * 0.34, s * 0.64), (s * 0.66, s * 0.64)], dim, stroke)
    line(d, [(s * 0.27, s * 0.82), (s * 0.73, s * 0.82)], dim, stroke)
    for r in (0.18, 0.32):
        arc(d, s * 0.50, s * 0.38, s * r, 208, 332, bright, stroke)


def _draw_ram_hammer(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    line(d, [(s * 0.14, s * 0.90), (s * 0.60, s * 0.40)], dim, w(s, 0.12))
    poly(
        d,
        [
            (s * 0.91, s * 0.41),
            (s * 0.76, s * 0.58),
            (s * 0.41, s * 0.25),
            (s * 0.56, s * 0.08),
        ],
        bright,
    )


def _draw_satellite(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.09)
    # panels barely tilt: any more and the pair reads as a bird, not a bus
    poly(
        d,
        [(s * 0.02, s * 0.38), (s * 0.36, s * 0.42), (s * 0.36, s * 0.62), (s * 0.02, s * 0.58)],
        dim,
    )
    poly(
        d,
        [(s * 0.98, s * 0.38), (s * 0.64, s * 0.42), (s * 0.64, s * 0.62), (s * 0.98, s * 0.58)],
        dim,
    )
    rect(d, (s * 0.38, s * 0.32, s * 0.62, s * 0.74), bright)
    line(d, [(s * 0.50, s * 0.32), (s * 0.50, s * 0.20)], bright, stroke)
    arc(d, s * 0.50, s * 0.20, s * 0.16, 200, 340, bright, stroke)


def _draw_satellite_dish(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.11)
    cx, cy, r = s * 0.42, s * 0.48, s * 0.34
    arc(d, cx, cy, r, 40, 220, bright, w(s, 0.14))
    line(d, [(cx, s * 0.74), (cx, s * 0.92)], dim, stroke)
    line(d, [(s * 0.24, s * 0.92), (s * 0.60, s * 0.92)], dim, stroke)
    dot(d, s * 0.60, s * 0.32, s * 0.10, bright)
    line(d, [(s * 0.72, s * 0.22), (s * 0.94, s * 0.04)], dim, stroke)


def _draw_scan_ring(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.10)
    nx, ny = s * 0.12, s * 0.50
    dot(d, nx, ny, s * 0.12, bright)
    arc(d, nx, ny, s * 0.30, 308, 52, bright, stroke)
    arc(d, nx, ny, s * 0.54, 308, 52, dim, stroke)
    for x, y in ((0.80, 0.16), (0.90, 0.52), (0.78, 0.88)):
        dot(d, s * x, s * y, s * 0.09, bright)


def _draw_scope_sweep(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    c, r = s / 2, s * 0.42
    ring(d, c, c, r, dim, w(s, 0.09))
    d.pieslice((c - r, c - r, c + r, c + r), 290, 340, fill=(*dim, A))
    line(d, [(c, c), (c + r * 0.94, c - r * 0.34)], bright, w(s, 0.11))
    dot(d, s * 0.70, s * 0.72, s * 0.10, bright)


def _draw_signal_bars(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    line(d, [(s * 0.03, s * 0.92), (s * 0.97, s * 0.92)], dim, w(s, 0.08))
    for cx, top in ((0.14, 0.66), (0.38, 0.50), (0.62, 0.30), (0.86, 0.08)):
        rect(d, (s * (cx - 0.08), s * top, s * (cx + 0.08), s * 0.89), bright)


def _draw_spectrum_hump(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    base = s * 0.86
    line(d, [(s * 0.03, base), (s * 0.97, base)], dim, w(s, 0.07))
    for x in (0.10, 0.90):  # noise floor either side of the carrier
        line(d, [(s * x, base), (s * x, s * 0.56)], dim, w(s, 0.10))
    line(
        d,
        [
            (s * 0.16, base),
            (s * 0.26, s * 0.68),
            (s * 0.36, s * 0.38),
            (s * 0.50, s * 0.22),
            (s * 0.64, s * 0.38),
            (s * 0.74, s * 0.68),
            (s * 0.84, base),
        ],
        bright,
        w(s, 0.11),
    )


def _draw_stream_nmea(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.11)
    rows = (
        (0.20, ((0.04, 0.28), (0.36, 0.58))),
        (0.50, ((0.10, 0.26), (0.34, 0.58))),
        (0.80, ((0.04, 0.32), (0.40, 0.58))),
    )
    for y, segments in rows:
        for x0, x1 in segments:
            line(d, [(s * x0, s * y), (s * x1, s * y)], dim, stroke)
    poly(d, [(s * 0.64, s * 0.18), (s * 0.96, s * 0.50), (s * 0.64, s * 0.82)], bright)


def _draw_trace_line(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    base = s * 0.66
    line(d, [(s * 0.03, base), (s * 0.72, base)], dim, w(s, 0.07))
    line(
        d,
        [
            (s * 0.05, base),
            (s * 0.13, base),
            (s * 0.18, s * 0.16),
            (s * 0.23, base),
            (s * 0.36, base),
            (s * 0.41, s * 0.32),
            (s * 0.46, base),
            (s * 0.58, base),
            (s * 0.63, s * 0.10),
            (s * 0.68, base),
            (s * 0.72, base),
        ],
        bright,
        w(s, 0.09),
    )
    poly(d, [(s * 0.74, s * 0.44), (s * 0.96, base), (s * 0.74, s * 0.88)], dim)


DRAWERS: dict[str, Drawer] = {
    "antenna-mast": _draw_antenna_mast,
    "burst-x": _draw_burst_x,
    "chip-radio": _draw_chip_radio,
    "crosshair-auto": _draw_crosshair_auto,
    "crosshair-fix": _draw_crosshair_fix,
    "dongle-stick": _draw_dongle_stick,
    "key-crack": _draw_key_crack,
    "list-tree": _draw_list_tree,
    "pin-pad": _draw_pin_pad,
    "pulse-check": _draw_pulse_check,
    "radio-tower": _draw_radio_tower,
    "ram-hammer": _draw_ram_hammer,
    "satellite": _draw_satellite,
    "satellite-dish": _draw_satellite_dish,
    "scan-ring": _draw_scan_ring,
    "scope-sweep": _draw_scope_sweep,
    "signal-bars": _draw_signal_bars,
    "spectrum-hump": _draw_spectrum_hump,
    "stream-nmea": _draw_stream_nmea,
    "trace-line": _draw_trace_line,
}
