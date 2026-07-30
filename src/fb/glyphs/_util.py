# CyberDeck framebuffer HMI — shared helpers for the glyph drawers

"""Constants and small helpers every glyph module draws with.

A *drawer* fills a ``s x s`` box on the icon grid with a two-tone symbol:
``bright`` for the subject, ``dim`` for its secondary detail (shadows, tracks,
grid lines, the far half of a pair). :mod:`src.fb.icons` picks the two tones for
the tile's hue — light tiles get a dark symbol — so a drawer never chooses its
own colours, it only decides which of the two each stroke uses.

Drawers live here rather than in :mod:`src.fb.icons` so the ~150 tool glyphs
split into reviewable per-family modules, mirroring the one-file-per-category
split of the tool data itself.
"""

from __future__ import annotations

from collections.abc import Callable

from PIL import ImageDraw

RGB = tuple[int, int, int]

#: Opaque alpha. Icons are drawn into an RGBA tile the compositor alpha-pastes.
A = 255

#: ``(draw, size, bright, dim) -> None`` — the shape every drawer takes.
Drawer = Callable[[ImageDraw.ImageDraw, int, RGB, RGB], None]


def w(s: int, frac: float = 0.09, minimum: int = 1) -> int:
    """A stroke width that scales with the grid but never vanishes.

    The grid is small (22px), so a width computed as a bare fraction rounds to 0
    on thin strokes and the shape disappears. Every drawer sizes its lines
    through here.
    """
    return max(minimum, round(s * frac))


def dot(d: ImageDraw.ImageDraw, x: float, y: float, r: float, color: RGB) -> None:
    """A filled circle centred on *(x, y)* — the most-repeated primitive."""
    d.ellipse((x - r, y - r, x + r, y + r), fill=(*color, A))


def ring(d: ImageDraw.ImageDraw, x: float, y: float, r: float, color: RGB, width: int) -> None:
    """A circle outline centred on *(x, y)*."""
    d.ellipse((x - r, y - r, x + r, y + r), outline=(*color, A), width=width)


def arc(
    d: ImageDraw.ImageDraw,
    x: float,
    y: float,
    r: float,
    start: float,
    end: float,
    color: RGB,
    width: int,
) -> None:
    """An arc of radius *r* centred on *(x, y)*, in Pillow's degrees-clockwise."""
    d.arc((x - r, y - r, x + r, y + r), start, end, fill=(*color, A), width=width)


def line(d: ImageDraw.ImageDraw, points: list[tuple[float, float]], color: RGB, width: int) -> None:
    """A polyline with rounded joins (Pillow leaves gaps at corners without it)."""
    d.line([c for p in points for c in p], fill=(*color, A), width=width, joint="curve")


def poly(d: ImageDraw.ImageDraw, points: list[tuple[float, float]], color: RGB) -> None:
    """A filled polygon."""
    d.polygon([c for p in points for c in p], fill=(*color, A))


def rect(
    d: ImageDraw.ImageDraw,
    box: tuple[float, float, float, float],
    color: RGB,
    width: int | None = None,
) -> None:
    """A rectangle — outlined when *width* is given, filled when it is not."""
    if width is None:
        d.rectangle(box, fill=(*color, A))
    else:
        d.rectangle(box, outline=(*color, A), width=width)


def magnifier(
    d: ImageDraw.ImageDraw,
    s: int,
    bright: RGB,
    *,
    cx: float = 0.42,
    cy: float = 0.42,
    r: float = 0.26,
) -> None:
    """The shared magnifier body: lens ring + a diagonal handle to lower-right.

    Seven catalogued glyphs are "a magnifier plus something inside the lens", so
    the body is drawn once here and each drawer adds only its own contents.
    """
    stroke = w(s, 0.1)
    ring(d, s * cx, s * cy, s * r, bright, stroke)
    off = s * r * 0.72
    line(
        d,
        [(s * cx + off, s * cy + off), (s * 0.86, s * 0.86)],
        bright,
        stroke,
    )
