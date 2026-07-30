# CyberDeck framebuffer HMI — glyphs for the machine-facing tool families

"""Drawers for the System / Hardware / Files tool glyphs.

This family is heavy on containers — chips, pin headers, panes, grids of
bytes. The convention here: the container (body outline, header, screen)
takes one tone and its contents the other, and the look-alikes are pushed
apart on silhouette — dots vs squares, framed vs frameless, one divider vs
two — so they stay tellable at 16px.
"""

from __future__ import annotations

from PIL import ImageDraw

from src.fb.glyphs._util import RGB, A, Drawer, arc, dot, line, magnifier, poly, rect, ring, w


def _draw_arrows_updown(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    poly(d, [(s * 0.3, s * 0.1), (s * 0.12, s * 0.4), (s * 0.48, s * 0.4)], bright)
    rect(d, (s * 0.24, s * 0.38, s * 0.36, s * 0.9), bright)
    poly(d, [(s * 0.7, s * 0.9), (s * 0.52, s * 0.6), (s * 0.88, s * 0.6)], dim)
    rect(d, (s * 0.64, s * 0.1, s * 0.76, s * 0.62), dim)


def _draw_bars_rising(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    line(d, [(s * 0.08, s * 0.85), (s * 0.92, s * 0.85)], dim, w(s, 0.07))
    rect(d, (s * 0.14, s * 0.58, s * 0.3, s * 0.81), bright)
    rect(d, (s * 0.42, s * 0.38, s * 0.58, s * 0.81), bright)
    rect(d, (s * 0.7, s * 0.16, s * 0.86, s * 0.81), bright)


def _draw_bus_taps(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    line(d, [(s * 0.08, s * 0.3), (s * 0.92, s * 0.3)], bright, w(s, 0.1))
    for x in (0.32, 0.68):
        line(d, [(s * x, s * 0.3), (s * x, s * 0.6)], dim, w(s, 0.08))
        dot(d, s * x, s * 0.68, s * 0.09, bright)


def _draw_byte_grid(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    h = s * 0.06
    for cy, tone in ((0.33, bright), (0.63, dim)):
        for cx in (0.16, 0.387, 0.613, 0.84):
            rect(d, (s * cx - h, s * cy - h, s * cx + h, s * cy + h), tone)


def _draw_chip_arc(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.1, s * 0.44, s * 0.52, s * 0.86), bright, w(s, 0.09))
    # broadcast arcs fan off the chip's top-right corner: inner bright, outer dim
    arc(d, s * 0.52, s * 0.44, s * 0.16, 270, 360, bright, w(s, 0.09))
    arc(d, s * 0.52, s * 0.44, s * 0.3, 270, 360, dim, w(s, 0.09))


def _draw_chip_with_pins(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.28, s * 0.28, s * 0.72, s * 0.72), bright, w(s, 0.09))
    rect(d, (s * 0.42, s * 0.42, s * 0.58, s * 0.58), dim)
    lw = w(s, 0.07)
    for p in (0.39, 0.61):
        line(d, [(s * p, s * 0.28), (s * p, s * 0.12)], dim, lw)
        line(d, [(s * p, s * 0.72), (s * p, s * 0.88)], dim, lw)
        line(d, [(s * 0.28, s * p), (s * 0.12, s * p)], dim, lw)
        line(d, [(s * 0.72, s * p), (s * 0.88, s * p)], dim, lw)


def _draw_columns_three(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.12, s * 0.2, s * 0.88, s * 0.8), bright, w(s, 0.08))
    for x in (0.373, 0.627):
        line(d, [(s * x, s * 0.2), (s * x, s * 0.8)], dim, w(s, 0.07))


def _draw_dot_grid(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # the one bright dot is the device that answered the probe
    for cy in (0.22, 0.5, 0.78):
        for cx in (0.22, 0.5, 0.78):
            tone = bright if cx == cy == 0.5 else dim
            dot(d, s * cx, s * cy, s * 0.085, tone)


def _draw_file_tree(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    lw = w(s, 0.08)
    line(d, [(s * 0.28, s * 0.12), (s * 0.28, s * 0.74)], dim, lw)
    line(d, [(s * 0.28, s * 0.42), (s * 0.6, s * 0.42)], dim, lw)
    line(d, [(s * 0.28, s * 0.74), (s * 0.6, s * 0.74)], dim, lw)
    dot(d, s * 0.28, s * 0.12, s * 0.08, bright)
    dot(d, s * 0.68, s * 0.42, s * 0.08, bright)
    dot(d, s * 0.68, s * 0.74, s * 0.08, bright)


def _draw_flash_arrow(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    line(
        d,
        [(s * 0.2, s * 0.5), (s * 0.2, s * 0.86), (s * 0.8, s * 0.86), (s * 0.8, s * 0.5)],
        dim,
        w(s, 0.09),
    )
    line(d, [(s * 0.5, s * 0.08), (s * 0.5, s * 0.44)], bright, w(s, 0.11))
    poly(d, [(s * 0.5, s * 0.68), (s * 0.32, s * 0.42), (s * 0.68, s * 0.42)], bright)


def _draw_folder(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    poly(
        d,
        [
            (s * 0.1, s * 0.2),
            (s * 0.38, s * 0.2),
            (s * 0.46, s * 0.3),
            (s * 0.9, s * 0.3),
            (s * 0.9, s * 0.78),
            (s * 0.1, s * 0.78),
        ],
        dim,
    )
    rect(d, (s * 0.1, s * 0.38, s * 0.9, s * 0.78), bright)


def _draw_gauge(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    arc(d, s * 0.5, s * 0.64, s * 0.4, 180, 360, dim, w(s, 0.1))
    line(d, [(s * 0.5, s * 0.64), (s * 0.7, s * 0.38)], bright, w(s, 0.1))
    dot(d, s * 0.5, s * 0.64, s * 0.08, bright)


def _draw_hard_disk(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.1, s * 0.26, s * 0.9, s * 0.74), bright, w(s, 0.09))
    line(d, [(s * 0.2, s * 0.6), (s * 0.6, s * 0.6)], dim, w(s, 0.07))
    dot(d, s * 0.76, s * 0.6, s * 0.06, bright)


def _draw_hex_grid(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    line(
        d,
        [
            (s * 0.5, s * 0.1),
            (s * 0.154, s * 0.3),
            (s * 0.154, s * 0.7),
            (s * 0.5, s * 0.9),
            (s * 0.846, s * 0.7),
            (s * 0.846, s * 0.3),
            (s * 0.5, s * 0.1),
        ],
        bright,
        w(s, 0.09),
    )
    dot(d, s * 0.5, s * 0.5, s * 0.11, dim)


def _draw_jtag_pins(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.1, s * 0.22, s * 0.9, s * 0.78), dim, w(s, 0.06))
    for cy in (0.39, 0.61):
        for cx in (0.22, 0.407, 0.593, 0.78):
            dot(d, s * cx, s * cy, s * 0.05, bright)


def _draw_lightning_bolt(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    bolt = [(0.58, 0.06), (0.26, 0.54), (0.46, 0.54), (0.4, 0.94), (0.76, 0.42), (0.54, 0.42)]
    poly(d, [(s * (x + 0.05), s * (y + 0.05)) for x, y in bolt], dim)  # drop shadow
    poly(d, [(s * x, s * y) for x, y in bolt], bright)


def _draw_list_lines(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    d.rounded_rectangle(
        (s * 0.14, s * 0.1, s * 0.86, s * 0.9),
        radius=s * 0.08,
        outline=(*dim, A),
        width=w(s, 0.07),
    )
    lw = w(s, 0.07)
    for y in (0.28, 0.44, 0.6):
        line(d, [(s * 0.26, s * y), (s * 0.74, s * y)], bright, lw)
    line(d, [(s * 0.26, s * 0.76), (s * 0.58, s * 0.76)], bright, lw)


def _draw_logic_trace(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    line(d, [(s * 0.08, s * 0.52), (s * 0.92, s * 0.52)], dim, w(s, 0.05))
    line(
        d,
        [
            (s * 0.08, s * 0.7),
            (s * 0.3, s * 0.7),
            (s * 0.3, s * 0.3),
            (s * 0.55, s * 0.3),
            (s * 0.55, s * 0.7),
            (s * 0.75, s * 0.7),
            (s * 0.75, s * 0.3),
            (s * 0.92, s * 0.3),
        ],
        bright,
        w(s, 0.1),
    )


def _draw_magnifier_wave(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    magnifier(d, s, bright)
    line(
        d,
        [(s * 0.28, s * 0.46), (s * 0.36, s * 0.34), (s * 0.46, s * 0.5), (s * 0.54, s * 0.38)],
        dim,
        w(s, 0.07),
    )


def _draw_nodes_link(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    lw = w(s, 0.08)
    line(d, [(s * 0.5, s * 0.28), (s * 0.22, s * 0.74)], dim, lw)
    line(d, [(s * 0.5, s * 0.28), (s * 0.78, s * 0.74)], dim, lw)
    for x, y in ((0.5, 0.28), (0.22, 0.74), (0.78, 0.74)):
        dot(d, s * x, s * y, s * 0.1, bright)


def _draw_page_corner(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    line(
        d,
        [
            (s * 0.6, s * 0.12),
            (s * 0.26, s * 0.12),
            (s * 0.26, s * 0.88),
            (s * 0.76, s * 0.88),
            (s * 0.76, s * 0.28),
            (s * 0.6, s * 0.12),
        ],
        bright,
        w(s, 0.08),
    )
    poly(d, [(s * 0.6, s * 0.12), (s * 0.6, s * 0.28), (s * 0.76, s * 0.28)], dim)
    lw = w(s, 0.06)
    line(d, [(s * 0.36, s * 0.5), (s * 0.66, s * 0.5)], dim, lw)
    line(d, [(s * 0.36, s * 0.64), (s * 0.66, s * 0.64)], dim, lw)


def _draw_panes_two(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.15, s * 0.21, s * 0.47, s * 0.79), dim)  # the active pane
    rect(d, (s * 0.12, s * 0.18, s * 0.88, s * 0.82), bright, w(s, 0.08))
    line(d, [(s * 0.5, s * 0.18), (s * 0.5, s * 0.82)], bright, w(s, 0.08))


def _draw_pie_slice(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    r = s * 0.38
    ring(d, s * 0.5, s * 0.5, r, dim, w(s, 0.09))
    d.pieslice((s * 0.5 - r, s * 0.5 - r, s * 0.5 + r, s * 0.5 + r), 270, 360, fill=(*bright, A))


def _draw_serial_plug(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    line(
        d,
        [
            (s * 0.12, s * 0.32),
            (s * 0.88, s * 0.32),
            (s * 0.72, s * 0.68),
            (s * 0.28, s * 0.68),
            (s * 0.12, s * 0.32),
        ],
        bright,
        w(s, 0.09),
    )
    for x in (0.34, 0.5, 0.66):
        dot(d, s * x, s * 0.48, s * 0.055, dim)


def _draw_split_panes(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    rect(d, (s * 0.15, s * 0.21, s * 0.85, s * 0.47), dim)  # the active pane
    rect(d, (s * 0.12, s * 0.18, s * 0.88, s * 0.82), bright, w(s, 0.08))
    line(d, [(s * 0.12, s * 0.5), (s * 0.88, s * 0.5)], bright, w(s, 0.08))


def _draw_terminal_chevron(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    d.rounded_rectangle(
        (s * 0.1, s * 0.16, s * 0.9, s * 0.84),
        radius=s * 0.08,
        outline=(*dim, A),
        width=w(s, 0.08),
    )
    line(d, [(s * 0.26, s * 0.36), (s * 0.44, s * 0.52), (s * 0.26, s * 0.68)], bright, w(s, 0.1))


def _draw_thermometer(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    line(d, [(s * 0.5, s * 0.14), (s * 0.5, s * 0.6)], dim, w(s, 0.18))
    line(d, [(s * 0.5, s * 0.36), (s * 0.5, s * 0.66)], bright, w(s, 0.08))
    dot(d, s * 0.5, s * 0.76, s * 0.15, bright)


def _draw_warn_triangle(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    line(
        d,
        [(s * 0.5, s * 0.1), (s * 0.9, s * 0.84), (s * 0.1, s * 0.84), (s * 0.5, s * 0.1)],
        bright,
        w(s, 0.09),
    )
    line(d, [(s * 0.5, s * 0.36), (s * 0.5, s * 0.58)], dim, w(s, 0.1))
    dot(d, s * 0.5, s * 0.7, s * 0.06, dim)


DRAWERS: dict[str, Drawer] = {
    "arrows-updown": _draw_arrows_updown,
    "bars-rising": _draw_bars_rising,
    "bus-taps": _draw_bus_taps,
    "byte-grid": _draw_byte_grid,
    "chip-arc": _draw_chip_arc,
    "chip-with-pins": _draw_chip_with_pins,
    "columns-three": _draw_columns_three,
    "dot-grid": _draw_dot_grid,
    "file-tree": _draw_file_tree,
    "flash-arrow": _draw_flash_arrow,
    "folder": _draw_folder,
    "gauge": _draw_gauge,
    "hard-disk": _draw_hard_disk,
    "hex-grid": _draw_hex_grid,
    "jtag-pins": _draw_jtag_pins,
    "lightning-bolt": _draw_lightning_bolt,
    "list-lines": _draw_list_lines,
    "logic-trace": _draw_logic_trace,
    "magnifier-wave": _draw_magnifier_wave,
    "nodes-link": _draw_nodes_link,
    "page-corner": _draw_page_corner,
    "panes-two": _draw_panes_two,
    "pie-slice": _draw_pie_slice,
    "serial-plug": _draw_serial_plug,
    "split-panes": _draw_split_panes,
    "terminal-chevron": _draw_terminal_chevron,
    "thermometer": _draw_thermometer,
    "warn-triangle": _draw_warn_triangle,
}
