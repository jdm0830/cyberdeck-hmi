# CyberDeck framebuffer HMI — glyphs for the Recon / DNS / Net / Sniff tools

"""Drawers for the scanning families: recon, DNS, networking and packet sniffing.

These are the "find things on the wire" tools, so the set shares a small
vocabulary: a magnifier for lookups, concentric arcs for anything that echoes,
a card/table outline for anything that lists addresses. Several of these glyphs
are siblings in the same grid, so each takes one base shape plus a single loud
mark — never more detail — and lets ``bright``/``dim`` carry the difference
between the subject and its backdrop.
"""

from __future__ import annotations

import math

from PIL import ImageDraw

from src.fb.glyphs._util import RGB, A, Drawer, arc, dot, line, magnifier, poly, rect, ring, w


def _draw_addr_card(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    d.rounded_rectangle(
        (s * 0.06, s * 0.26, s * 0.94, s * 0.74),
        radius=s * 0.12,
        outline=(*dim, A),
        width=w(s, 0.09),
    )
    rect(d, (s * 0.06, s * 0.34, s * 0.30, s * 0.66), bright)
    # two dashes, not three: a third row closes the gaps to under a pixel
    for y, x1 in ((0.40, 0.88), (0.60, 0.72)):
        line(d, [(s * 0.42, s * y), (s * x1, s * y)], bright, w(s, 0.09))


def _draw_bars_arrow(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    for x0, top in ((0.06, 0.62), (0.38, 0.46), (0.70, 0.30)):
        rect(d, (s * x0, s * top, s * (x0 + 0.24), s * 0.96), bright)
    poly(d, [(s * 0.62, s * 0.22), (s * 0.98, s * 0.22), (s * 0.80, s * 0.02)], dim)


def _draw_binoculars(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    for x in (0.28, 0.72):
        rect(d, (s * (x - 0.18), s * 0.14, s * (x + 0.16), s * 0.44), dim)
        ring(d, s * x, s * 0.66, s * 0.22, bright, w(s, 0.1))
    line(d, [(s * 0.40, s * 0.66), (s * 0.60, s * 0.66)], dim, w(s, 0.11))


def _draw_cable_plug(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    for x in (0.38, 0.62):
        line(d, [(s * x, s * 0.06), (s * x, s * 0.34)], dim, w(s, 0.1))
    d.rounded_rectangle((s * 0.24, s * 0.26, s * 0.76, s * 0.54), radius=s * 0.1, fill=(*bright, A))
    line(
        d,
        [(s * 0.5, s * 0.54), (s * 0.5, s * 0.74), (s * 0.86, s * 0.82), (s * 0.86, s * 0.99)],
        dim,
        w(s, 0.12),
    )


def _draw_chain_links(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # links march up the diagonal alternating tone so the overlaps read as
    # interlocking rather than as one lumpy sausage.
    stroke = w(s, 0.1)
    for (cx, cy), color in (((0.24, 0.74), bright), ((0.48, 0.52), dim), ((0.72, 0.30), bright)):
        d.ellipse(
            (s * (cx - 0.22), s * (cy - 0.17), s * (cx + 0.22), s * (cy + 0.17)),
            outline=(*color, A),
            width=stroke,
        )
    poly(d, [(s * 0.98, s * 0.02), (s * 0.70, s * 0.04), (s * 0.96, s * 0.30)], dim)


def _draw_claw_marks(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    slashes = (
        ((0.10, 0.04), (0.40, 0.66), 0.10, bright),
        ((0.40, 0.02), (0.70, 0.86), 0.10, bright),
        ((0.70, 0.10), (0.94, 0.60), 0.09, dim),
    )
    for (tx, ty), (bx, by), half, color in slashes:
        poly(
            d,
            [
                (s * (tx - half), s * ty),
                (s * (tx + half), s * ty),
                (s * (bx + half * 0.2), s * by),
                (s * (bx - half * 0.2), s * by),
            ],
            color,
        )


def _draw_crosshair_packet(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    ring(d, s * 0.5, s * 0.5, s * 0.36, dim, w(s, 0.09))
    stroke = w(s, 0.09)
    for a, b in ((0.02, 0.24), (0.76, 0.98)):
        line(d, [(s * 0.5, s * a), (s * 0.5, s * b)], bright, stroke)
        line(d, [(s * a, s * 0.5), (s * b, s * 0.5)], bright, stroke)
    rect(d, (s * 0.38, s * 0.40, s * 0.62, s * 0.60), bright)


def _draw_dossier_card(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.06, s * 0.14, s * 0.94, s * 0.86), dim, w(s, 0.09))
    dot(d, s * 0.30, s * 0.38, s * 0.13, bright)
    for y in (0.30, 0.46):
        line(d, [(s * 0.52, s * y), (s * 0.82, s * y)], bright, w(s, 0.08))
    line(d, [(s * 0.18, s * 0.68), (s * 0.82, s * 0.68)], bright, w(s, 0.08))


def _draw_dual_bars(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.06, s * 0.24, s * 0.64, s * 0.44), bright)
    poly(d, [(s * 0.62, s * 0.14), (s * 0.98, s * 0.34), (s * 0.62, s * 0.54)], bright)
    rect(d, (s * 0.36, s * 0.56, s * 0.94, s * 0.76), dim)
    poly(d, [(s * 0.38, s * 0.46), (s * 0.02, s * 0.66), (s * 0.38, s * 0.86)], dim)


def _draw_folder_share(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.02, s * 0.16, s * 0.26, s * 0.32), dim)
    rect(d, (s * 0.02, s * 0.28, s * 0.46, s * 0.86), dim, w(s, 0.1))
    for y, tip in ((0.42, 0.98), (0.70, 0.84)):
        line(d, [(s * 0.52, s * y), (s * (tip - 0.14), s * y)], bright, w(s, 0.09))
        poly(
            d,
            [
                (s * (tip - 0.16), s * (y - 0.1)),
                (s * tip, s * y),
                (s * (tip - 0.16), s * (y + 0.1)),
            ],
            bright,
        )


def _draw_funnel_packets(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    poly(
        d,
        [
            (s * 0.02, s * 0.22),
            (s * 0.98, s * 0.22),
            (s * 0.60, s * 0.56),
            (s * 0.60, s * 0.72),
            (s * 0.40, s * 0.72),
            (s * 0.40, s * 0.56),
        ],
        bright,
    )
    for x in (0.04, 0.43, 0.82):
        rect(d, (s * x, s * 0.02, s * (x + 0.14), s * 0.16), dim)
    rect(d, (s * 0.42, s * 0.80, s * 0.58, s * 0.96), dim)


def _draw_gauge_needle(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    cx, cy, r = s * 0.5, s * 0.80, s * 0.46
    # the scale is three arc segments rather than an arc plus tick marks: at
    # 22px a tick drawn beside the arc closes the gap and both turn to blur.
    for start in (184, 244, 304):
        arc(d, cx, cy, r, start, start + 48, dim, w(s, 0.12))
    line(d, [(cx, cy), (s * 0.78, s * 0.44)], bright, w(s, 0.11))
    dot(d, cx, cy, s * 0.12, bright)


def _draw_globe_pin(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    cx, cy, r = s * 0.32, s * 0.36, s * 0.30
    ring(d, cx, cy, r, bright, w(s, 0.09))
    thin = max(1, s // 20)
    line(d, [(cx - r, cy), (cx + r, cy)], dim, thin)
    d.ellipse((cx - r * 0.44, cy - r, cx + r * 0.44, cy + r), outline=(*dim, A), width=thin)
    poly(d, [(s * 0.66, s * 0.76), (s * 0.94, s * 0.76), (s * 0.80, s * 0.99)], bright)
    dot(d, s * 0.80, s * 0.72, s * 0.15, bright)


def _draw_graph_plot(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.04, s * 0.12, s * 0.96, s * 0.88), dim, w(s, 0.07))
    thin = max(1, s // 20)
    line(d, [(s * 0.5, s * 0.12), (s * 0.5, s * 0.88)], dim, thin)
    line(d, [(s * 0.04, s * 0.5), (s * 0.96, s * 0.5)], dim, thin)
    line(
        d,
        [
            (s * 0.12, s * 0.74),
            (s * 0.32, s * 0.50),
            (s * 0.48, s * 0.62),
            (s * 0.66, s * 0.32),
            (s * 0.88, s * 0.22),
        ],
        bright,
        w(s, 0.1),
    )


def _draw_hop_bars(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    for y, end in ((0.20, 0.96), (0.50, 0.62), (0.80, 0.82)):
        rect(d, (s * 0.34, s * (y - 0.09), s * end, s * (y + 0.09)), dim)
        dot(d, s * 0.14, s * y, s * 0.12, bright)


def _draw_line_tap(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    line(d, [(s * 0.02, s * 0.34), (s * 0.98, s * 0.34)], bright, w(s, 0.1))
    rect(d, (s * 0.34, s * 0.20, s * 0.66, s * 0.50), dim)
    line(d, [(s * 0.5, s * 0.50), (s * 0.5, s * 0.84)], dim, w(s, 0.09))
    dot(d, s * 0.5, s * 0.86, s * 0.11, bright)


def _draw_list_branch(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    stroke = w(s, 0.1)
    line(d, [(s * 0.16, s * 0.06), (s * 0.16, s * 0.84)], dim, stroke)
    for y in (0.20, 0.50, 0.80):
        line(d, [(s * 0.16, s * y), (s * 0.56, s * y)], dim, w(s, 0.08))
        dot(d, s * 0.72, s * y, s * 0.13, bright)


def _draw_mac_tag(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    body = [
        (s * 0.02, s * 0.50),
        (s * 0.32, s * 0.12),
        (s * 0.96, s * 0.12),
        (s * 0.96, s * 0.88),
        (s * 0.32, s * 0.88),
    ]
    line(d, [*body, body[0]], dim, w(s, 0.1))
    dot(d, s * 0.34, s * 0.50, s * 0.09, bright)
    for y in (0.36, 0.64):
        line(d, [(s * 0.54, s * y), (s * 0.84, s * y)], bright, w(s, 0.08))


def _draw_magnifier_dots(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    magnifier(d, s, bright, cx=0.42, cy=0.40, r=0.30)
    # a triangle of hosts, not a row: three dots on one line merge into a dash
    # and the glyph becomes magnifier-globe.
    for x, y in ((0.42, 0.25), (0.27, 0.51), (0.56, 0.51)):
        dot(d, s * x, s * y, s * 0.08, dim)


def _draw_magnifier_globe(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    magnifier(d, s, bright, cx=0.42, cy=0.40, r=0.30)
    cx, cy = s * 0.42, s * 0.40
    d.ellipse((cx - s * 0.09, cy - s * 0.2, cx + s * 0.09, cy + s * 0.2), outline=(*dim, A))
    line(d, [(cx - s * 0.2, cy), (cx + s * 0.2, cy)], dim, max(1, s // 20))


def _draw_map_fold(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.02, s * 0.16, s * 0.98, s * 0.84), bright, w(s, 0.09))
    for x, bulge in ((0.36, -0.05), (0.68, 0.05)):
        line(
            d,
            [(s * x, s * 0.16), (s * (x + bulge), s * 0.5), (s * x, s * 0.84)],
            dim,
            w(s, 0.07),
        )
    dot(d, s * 0.18, s * 0.44, s * 0.11, dim)


def _draw_mask_band(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    poly(
        d,
        [
            (s * 0.02, s * 0.26),
            (s * 0.5, s * 0.36),
            (s * 0.98, s * 0.26),
            (s * 0.90, s * 0.70),
            (s * 0.5, s * 0.60),
            (s * 0.10, s * 0.70),
        ],
        bright,
    )
    for x in (0.28, 0.72):
        dot(d, s * x, s * 0.45, s * 0.11, dim)


def _draw_monitor_tag(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.04, s * 0.20, s * 0.72, s * 0.62), bright, w(s, 0.1))
    stroke = w(s, 0.1)
    line(d, [(s * 0.38, s * 0.62), (s * 0.38, s * 0.80)], bright, stroke)
    line(d, [(s * 0.16, s * 0.82), (s * 0.60, s * 0.82)], bright, stroke)
    rect(d, (s * 0.76, s * 0.04, s * 0.98, s * 0.26), dim)


def _draw_packet_drop(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.14, s * 0.06, s * 0.86, s * 0.44), bright, w(s, 0.09))
    thin = max(1, s // 20)
    for y, x1 in ((0.20, 0.74), (0.31, 0.58)):
        line(d, [(s * 0.28, s * y), (s * x1, s * y)], dim, thin)
    for cx, cy in ((0.32, 0.72), (0.66, 0.86)):
        poly(
            d,
            [(s * (cx - 0.09), s * cy), (s * (cx + 0.09), s * cy), (s * cx, s * (cy - 0.18))],
            bright,
        )
        dot(d, s * cx, s * (cy + 0.02), s * 0.1, bright)


def _draw_ping_echo(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    cx, cy = s * 0.16, s * 0.5
    dot(d, cx, cy, s * 0.14, bright)
    # +-55 degrees keeps the widest arc inside the box; wider and it clips flat.
    for i, frac in enumerate((0.26, 0.42, 0.58)):
        arc(d, cx, cy, s * frac, 305, 415, bright if i == 0 else dim, w(s, 0.1))


def _draw_proxy_detour(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    line(
        d,
        [
            (s * 0.02, s * 0.74),
            (s * 0.24, s * 0.74),
            (s * 0.40, s * 0.34),
            (s * 0.60, s * 0.34),
            (s * 0.76, s * 0.74),
            (s * 0.86, s * 0.74),
        ],
        bright,
        w(s, 0.1),
    )
    rect(d, (s * 0.38, s * 0.18, s * 0.62, s * 0.46), dim)
    poly(d, [(s * 0.82, s * 0.60), (s * 0.99, s * 0.74), (s * 0.82, s * 0.88)], bright)


def _draw_radar_bars(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # the dome is struck from below the box so only its crown shows over the bars
    arc(d, s * 0.5, s * 0.94, s * 0.74, 200, 340, dim, w(s, 0.1))
    for x0, top in ((0.14, 0.70), (0.42, 0.56), (0.70, 0.42)):
        rect(d, (s * x0, s * top, s * (x0 + 0.18), s * 0.96), bright)


def _draw_radar_sweep(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    c, r = s * 0.5, s * 0.42
    ring(d, c, c, r, dim, w(s, 0.09))
    d.pieslice((c - r, c - r, c + r, c + r), 288, 342, fill=(*bright, A))
    dot(d, s * 0.74, s * 0.76, s * 0.09, bright)


def _draw_ray_fan(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    ox, oy = s * 0.10, s * 0.5
    dot(d, ox, oy, s * 0.12, bright)
    # each ray is a wedge wide at the source and pointed at the far end — a
    # drawn arrowhead is mush at 16px, and a wedge widening outward reads as
    # five arrows pointing the wrong way.
    for i, deg in enumerate((-54, -27, 0, 27, 54)):
        a = math.radians(deg)
        length = s * (0.88 if deg == 0 else 0.82)
        bx, by = ox + math.cos(a) * s * 0.12, oy + math.sin(a) * s * 0.12
        px, py = -math.sin(a) * s * 0.085, math.cos(a) * s * 0.085
        tip = (ox + math.cos(a) * length, oy + math.sin(a) * length)
        poly(d, [(bx + px, by + py), (bx - px, by - py), tip], bright if i % 2 == 0 else dim)


def _draw_seal_ribbon(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    cx, cy = s * 0.5, s * 0.36
    # a scalloped disc, not a ring with spokes — long spokes read as a spider.
    notches = []
    for k in range(16):
        a = math.radians(k * 22.5)
        r = s * (0.32 if k % 2 else 0.27)
        notches.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
    poly(d, notches, bright)
    ring(d, cx, cy, s * 0.14, dim, w(s, 0.08))
    poly(
        d,
        [(s * 0.32, s * 0.56), (s * 0.48, s * 0.60), (s * 0.44, s * 0.98), (s * 0.26, s * 0.86)],
        dim,
    )
    poly(
        d,
        [(s * 0.52, s * 0.60), (s * 0.68, s * 0.56), (s * 0.74, s * 0.86), (s * 0.56, s * 0.98)],
        dim,
    )


def _draw_shark_fin(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    poly(
        d,
        [(s * 0.14, s * 0.56), (s * 0.54, s * 0.02), (s * 0.70, s * 0.34), (s * 0.88, s * 0.56)],
        bright,
    )
    for y in (0.78, 0.94):
        line(
            d,
            [
                (s * 0.02, s * y),
                (s * 0.26, s * (y - 0.1)),
                (s * 0.50, s * y),
                (s * 0.74, s * (y - 0.1)),
                (s * 0.98, s * y),
            ],
            dim,
            w(s, 0.09),
        )


def _draw_shovel(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # barely off-vertical: a true diagonal shovel merges shaft into blade and
    # the whole thing reads as a bent stick.
    line(d, [(s * 0.62, s * 0.10), (s * 0.48, s * 0.54)], bright, w(s, 0.13))
    line(d, [(s * 0.40, s * 0.08), (s * 0.84, s * 0.08)], dim, w(s, 0.12))
    poly(
        d,
        [(s * 0.20, s * 0.50), (s * 0.76, s * 0.50), (s * 0.62, s * 0.92), (s * 0.34, s * 0.92)],
        bright,
    )


def _draw_signpost(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    line(d, [(s * 0.5, s * 0.08), (s * 0.5, s * 0.98)], dim, w(s, 0.12))
    poly(
        d,
        [
            (s * 0.28, s * 0.14),
            (s * 0.82, s * 0.14),
            (s * 0.98, s * 0.28),
            (s * 0.82, s * 0.42),
            (s * 0.28, s * 0.42),
        ],
        bright,
    )
    poly(
        d,
        [
            (s * 0.72, s * 0.52),
            (s * 0.18, s * 0.52),
            (s * 0.02, s * 0.66),
            (s * 0.18, s * 0.80),
            (s * 0.72, s * 0.80),
        ],
        bright,
    )


def _draw_socket_outlet(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    d.rounded_rectangle(
        (s * 0.06, s * 0.04, s * 0.94, s * 0.96),
        radius=s * 0.2,
        outline=(*dim, A),
        width=w(s, 0.09),
    )
    for x in (0.28, 0.56):
        rect(d, (s * x, s * 0.24, s * (x + 0.16), s * 0.52), bright)
    ring(d, s * 0.5, s * 0.72, s * 0.11, bright, w(s, 0.08))


def _draw_spider_web(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    ox, oy = s * 0.06, s * 0.06
    # anchored in the top-left corner: 0..90 deg is exactly the quadrant that
    # opens right-and-down, so the web fills the box instead of hanging in it.
    for r in (0.36, 0.64, 0.92):
        arc(d, ox, oy, s * r, 0, 90, dim, w(s, 0.09))
    for deg in (6, 45, 84):
        a = math.radians(deg)
        line(
            d,
            [(ox, oy), (ox + math.cos(a) * s, oy + math.sin(a) * s)],
            bright,
            w(s, 0.09),
        )
    dot(d, ox, oy, s * 0.12, bright)


def _draw_stacked_pulses(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rows = ((0.20, 0.30, bright), (0.50, 0.48, dim), (0.80, 0.24, bright))
    for y, spike, color in rows:
        line(
            d,
            [
                (s * 0.02, s * y),
                (s * spike, s * y),
                (s * (spike + 0.09), s * (y - 0.16)),
                (s * (spike + 0.18), s * y),
                (s * 0.98, s * y),
            ],
            color,
            w(s, 0.09),
        )


def _draw_table_rows(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.04, s * 0.10, s * 0.96, s * 0.90), dim, w(s, 0.08))
    for y in (0.37, 0.63):
        line(d, [(s * 0.04, s * y), (s * 0.96, s * y)], dim, w(s, 0.07))
    for y in (0.23, 0.50, 0.77):
        dot(d, s * 0.22, s * y, s * 0.08, bright)


def _draw_waypoint_path(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    bends = [(0.10, 0.86), (0.32, 0.50), (0.56, 0.72)]
    flag = (0.78, 0.30)
    line(d, [(s * x, s * y) for x, y in [*bends, flag]], dim, w(s, 0.1))
    for x, y in bends:
        dot(d, s * x, s * y, s * 0.11, bright)
    line(d, [(s * flag[0], s * flag[1]), (s * flag[0], s * 0.06)], bright, w(s, 0.08))
    poly(d, [(s * 0.78, s * 0.06), (s * 0.98, s * 0.16), (s * 0.78, s * 0.26)], bright)


DRAWERS: dict[str, Drawer] = {
    "addr-card": _draw_addr_card,
    "bars-arrow": _draw_bars_arrow,
    "binoculars": _draw_binoculars,
    "cable-plug": _draw_cable_plug,
    "chain-links": _draw_chain_links,
    "claw-marks": _draw_claw_marks,
    "crosshair-packet": _draw_crosshair_packet,
    "dossier-card": _draw_dossier_card,
    "dual-bars": _draw_dual_bars,
    "folder-share": _draw_folder_share,
    "funnel-packets": _draw_funnel_packets,
    "gauge-needle": _draw_gauge_needle,
    "globe-pin": _draw_globe_pin,
    "graph-plot": _draw_graph_plot,
    "hop-bars": _draw_hop_bars,
    "line-tap": _draw_line_tap,
    "list-branch": _draw_list_branch,
    "mac-tag": _draw_mac_tag,
    "magnifier-dots": _draw_magnifier_dots,
    "magnifier-globe": _draw_magnifier_globe,
    "map-fold": _draw_map_fold,
    "mask-band": _draw_mask_band,
    "monitor-tag": _draw_monitor_tag,
    "packet-drop": _draw_packet_drop,
    "ping-echo": _draw_ping_echo,
    "proxy-detour": _draw_proxy_detour,
    "radar-bars": _draw_radar_bars,
    "radar-sweep": _draw_radar_sweep,
    "ray-fan": _draw_ray_fan,
    "seal-ribbon": _draw_seal_ribbon,
    "shark-fin": _draw_shark_fin,
    "shovel": _draw_shovel,
    "signpost": _draw_signpost,
    "socket-outlet": _draw_socket_outlet,
    "spider-web": _draw_spider_web,
    "stacked-pulses": _draw_stacked_pulses,
    "table-rows": _draw_table_rows,
    "waypoint-path": _draw_waypoint_path,
}
