# CyberDeck framebuffer HMI — drawn multi-colour status icons

"""Vector-ish status icons drawn with Pillow, in full colour.

The fbterm TUI could only show one bold ANSI colour, so its status bar fell back
to flat glyphs (``⊕ ≋``). The direct-framebuffer panel does full RGB565, so here
each icon is *drawn* — two-tone and state-coloured — for real impact:

- ``wifi`` — a three-arc fan + dot. Bright inner + dimmer outer (the two tones).
  ``state`` picks the palette: ``on`` = accent (green), ``off``/``none`` = muted
  (grey — a disabled radio reads as grey), ``eth`` swaps in the wired glyph.

:func:`render` returns a transparent RGBA image the compositor alpha-pastes, so
icons drop onto any background. Colours resolve through the prefs palette, so the
in-UI colour picker retunes them like everything else.
"""

from __future__ import annotations

import math

from PIL import Image, ImageDraw

from src.fb.colors import resolve_color

RGB = tuple[int, int, int]
STATES = ("on", "off", "eth", "none")

A = 255  # opaque alpha shorthand


def _dim(color: RGB, bg: RGB, amount: float = 0.55) -> RGB:
    """Blend *color* toward *bg* to get the dimmer second tone."""
    return tuple(round(c * amount + b * (1 - amount)) for c, b in zip(color, bg, strict=True))  # type: ignore[return-value]


def _palette(state: str, prefs: dict[str, str] | None) -> tuple[RGB, RGB, str]:
    """(bright, dim, glyph) for a network *state* (drives wifi/eth colour)."""
    bg = resolve_color("surface", prefs)
    if state == "eth":
        base = resolve_color("accent", prefs)
        return base, _dim(base, bg), "eth"
    if state == "on":
        base = resolve_color("accent", prefs)  # connected -> green
        return base, _dim(base, bg), "wifi"
    grey = resolve_color("muted", prefs)  # off / offline -> grey
    return grey, _dim(grey, bg), "wifi"


# network icons take their colour from state; everything else from `color`,
# defaulting to a per-icon hue so the set reads as playful colour, not all-green.
_NETWORK = {"wifi", "eth"}

_ICON_HUE = {
    "getstarted": "#5cff8f",  # green — go
    "explore": "#ff6b57",  # coral
    "controls": "#4cc4ff",  # cyan
    "settings": "#c792ff",  # purple
    "power": "#ff5c57",  # red
    "netmodes": "#3ff0c8",  # teal
    "battery": "#7dff5c",  # lime
    "clock": "#ffd166",  # yellow
    "clipboard": "#ffb84d",  # amber
    "jobs": "#9d7bff",  # violet
    "bluetooth": "#4a9eff",  # blue — the BT rune
}


# Native pixel grid: icons are drawn small and scaled NEAREST for crisp,
# high-res pixel-art edges — the cheeky old-shareware look.
_GRID = 22
_WHITE = (245, 245, 255)
RSS_FRAMES = 3  # the network RSS icon animates its broadcast waves


def _lighten(c: RGB, f: float = 0.4) -> RGB:
    return tuple(round(v + (255 - v) * f) for v in c)  # type: ignore[return-value]


def _darken(c: RGB, f: float = 0.42) -> RGB:
    return tuple(round(v * (1 - f)) for v in c)  # type: ignore[return-value]


def _is_light(c: RGB) -> bool:
    """Perceived-luminance test — light tiles need a dark symbol, not white."""
    return (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) > 150


def _symbol_tones(hue: RGB) -> tuple[RGB, RGB]:
    """(bright, dim) for a symbol that stays legible on *hue* — dark on light."""
    if _is_light(hue):
        return _darken(hue, 0.72), _darken(hue, 0.45)  # dark, colour-matched
    return _WHITE, _lighten(hue, 0.55)  # white on a dark tile


def _tile(hue: RGB) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    """A rounded-square app-icon tile in *hue*, with a 1px shareware bevel."""
    n = _GRID
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, n - 1, n - 1), radius=max(2, n // 6), fill=(*hue, A))
    hi, lo = _lighten(hue), _darken(hue)
    d.line((2, 1, n - 3, 1), fill=(*hi, A))
    d.line((1, 2, 1, n - 3), fill=(*hi, A))
    d.line((2, n - 2, n - 3, n - 2), fill=(*lo, A))
    d.line((n - 2, 2, n - 2, n - 3), fill=(*lo, A))
    return img, d


def _draw_rss(d: ImageDraw.ImageDraw, n: int, frame: int) -> None:
    """RSS broadcast mark (white): a dot + up to two waves, by *frame*."""
    w = (*_WHITE, A)
    cx, cy = n * 0.3, n * 0.72
    r = max(1, n // 12)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=w)
    lw = max(2, n // 9)
    for i, rr in enumerate((n * 0.28, n * 0.5)):
        if frame > i:
            d.arc((cx - rr, cy - rr, cx + rr, cy + rr), 267, 363, fill=w, width=lw)


def render(
    name: str,
    state: str = "on",
    size: int = 16,
    prefs: dict[str, str] | None = None,
    color: str | None = None,
    frame: int = 0,
) -> Image.Image:
    """A ``size x size`` shareware-style app-icon (coloured tile + white symbol).

    The network icon (``wifi``/``eth``) is an **orange RSS feed** that animates
    its broadcast waves by *frame* (grey + static when off). Every other icon is
    a white symbol on its per-name hue tile. Drawn on a small grid and scaled
    NEAREST for crisp pixel edges.
    """
    if name in _NETWORK:
        connected = state in ("on", "eth")
        hue = resolve_color("#ee7b2f" if connected else "muted", prefs)
        img, d = _tile(hue)
        _draw_rss(d, _GRID, frame if connected else RSS_FRAMES - 1)
    else:
        hue = resolve_color(color or _ICON_HUE.get(name, "accent"), prefs)
        img, d = _tile(hue)
        bright, dim = _symbol_tones(hue)
        _DRAWERS.get(name, _draw_dot)(d, _GRID, bright, dim)
    return img.resize((size, size), Image.NEAREST)


def icon_names() -> tuple[str, ...]:
    """Every drawable icon name (for tests / validation)."""
    return tuple(_DRAWERS)


# --- drawers (each fills a size x size box, two-tone: bright + dim) ----------


def _draw_dot(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    r = s * 0.28
    c = s / 2
    d.ellipse((c - r, c - r, c + r, c + r), fill=(*bright, A))


def _draw_wifi(draw: ImageDraw.ImageDraw, size: int, bright: RGB, dim: RGB) -> None:
    cx = size / 2
    base = size - size * 0.18  # dot near the bottom
    width = max(1, size // 8)
    dot = max(1, size // 9)
    draw.ellipse((cx - dot, base - dot, cx + dot, base + dot), fill=(*bright, 255))
    # three fanned arcs; innermost bright, outer two dimmed for depth
    for i, frac in enumerate((0.26, 0.42, 0.58)):
        r = size * frac
        color = bright if i == 0 else dim
        draw.arc((cx - r, base - r, cx + r, base + r), 213, 327, fill=(*color, 255), width=width)


def _draw_eth(draw: ImageDraw.ImageDraw, size: int, bright: RGB, dim: RGB) -> None:
    # a plug body with two prongs — enough to read as "wired" at 16px
    w = max(1, size // 8)
    x0, x1 = size * 0.24, size * 0.76
    body_top, body_bot = size * 0.42, size * 0.72
    draw.rectangle((x0, body_top, x1, body_bot), outline=(*bright, 255), width=w)
    for px in (size * 0.38, size * 0.62):
        draw.line((px, body_top, px, size * 0.28), fill=(*dim, 255), width=w)
    draw.line((cx := size / 2, body_bot, cx, size * 0.9), fill=(*bright, 255), width=w)


def _draw_getstarted(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # a play triangle -> "go / start"
    d.polygon([(s * 0.36, s * 0.24), (s * 0.36, s * 0.76), (s * 0.76, s * 0.5)], fill=(*bright, A))


def _draw_explore(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # a compass: dim ring + a two-tone needle
    c, r = s / 2, s * 0.42
    d.ellipse((c - r, c - r, c + r, c + r), outline=(*dim, A), width=max(1, s // 10))
    d.polygon([(c, c - r * 0.72), (c - s * 0.12, c), (c + s * 0.12, c)], fill=(*bright, A))
    d.polygon([(c, c + r * 0.72), (c - s * 0.12, c), (c + s * 0.12, c)], fill=(*dim, A))


def _draw_controls(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # two slider tracks (dim) with knobs (bright) at different positions
    w = max(1, s // 10)
    kr = s * 0.12
    for y, kx in ((s * 0.36, s * 0.64), (s * 0.64, s * 0.38)):
        d.line((s * 0.2, y, s * 0.8, y), fill=(*dim, A), width=w)
        d.ellipse((kx - kr, y - kr, kx + kr, y + kr), fill=(*bright, A))


def _draw_settings(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # a gear: bright ring + dim teeth + dim hub
    c, r, w = s / 2, s * 0.28, max(1, s // 9)
    d.ellipse((c - r, c - r, c + r, c + r), outline=(*bright, A), width=w)
    for k in range(8):
        a = math.radians(k * 45)
        x, y = math.cos(a), math.sin(a)
        d.line(
            (c + x * r, c + y * r, c + x * (r + s * 0.16), c + y * (r + s * 0.16)),
            fill=(*dim, A),
            width=w,
        )
    hr = s * 0.1
    d.ellipse((c - hr, c - hr, c + hr, c + hr), fill=(*dim, A))


def _draw_power(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # power symbol: dim ring open at the top + a bright vertical bar
    c, r, w = s / 2, s * 0.32, max(1, s // 8)
    d.arc((c - r, c - r, c + r, c + r), 305, 235, fill=(*dim, A), width=w)
    d.line((c, c - r - s * 0.04, c, c + s * 0.02), fill=(*bright, A), width=w)


def _draw_netmodes(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # three linked nodes -> network topology / modes
    w = max(1, s // 11)
    nodes = [(s * 0.28, s * 0.34), (s * 0.72, s * 0.34), (s * 0.5, s * 0.72)]
    for i in range(len(nodes)):
        d.line((*nodes[i], *nodes[(i + 1) % len(nodes)]), fill=(*dim, A), width=w)
    nr = s * 0.11
    for nx, ny in nodes:
        d.ellipse((nx - nr, ny - nr, nx + nr, ny + nr), fill=(*bright, A))


def _draw_battery(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # dim body + terminal nub + a bright charge-level fill
    w = max(1, s // 11)
    x0, y0, x1, y1 = s * 0.14, s * 0.34, s * 0.78, s * 0.66
    d.rounded_rectangle((x0, y0, x1, y1), radius=s * 0.06, outline=(*dim, A), width=w)
    d.rectangle((x1, s * 0.44, x1 + s * 0.08, s * 0.56), fill=(*dim, A))
    pad = w + 1
    level = (x1 - x0 - 2 * pad) * 0.68
    d.rectangle((x0 + pad, y0 + pad, x0 + pad + level, y1 - pad), fill=(*bright, A))


def _draw_clock(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    c, r, w = s / 2, s * 0.42, max(1, s // 10)
    d.ellipse((c - r, c - r, c + r, c + r), outline=(*dim, A), width=w)
    d.line((c, c, c, c - r * 0.6), fill=(*bright, A), width=w)  # minute hand up
    d.line((c, c, c + r * 0.42, c), fill=(*bright, A), width=w)  # hour hand right


def _draw_clipboard(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # a board (dim) with a bright clip and dim text lines
    w = max(1, s // 11)
    x0, y0, x1, y1 = s * 0.24, s * 0.2, s * 0.76, s * 0.84
    d.rounded_rectangle((x0, y0, x1, y1), radius=s * 0.07, outline=(*dim, A), width=w)
    cw = s * 0.22
    d.rounded_rectangle(
        (s / 2 - cw / 2, s * 0.12, s / 2 + cw / 2, s * 0.3), radius=s * 0.04, fill=(*bright, A)
    )
    lw = max(1, s // 14)
    for ly in (s * 0.46, s * 0.58, s * 0.7):
        d.line((x0 + s * 0.09, ly, x1 - s * 0.09, ly), fill=(*dim, A), width=lw)


def _draw_jobs(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # an activity waveform -> running work
    w = max(1, s // 9)
    d.line((s * 0.12, s * 0.5, s * 0.88, s * 0.5), fill=(*dim, A), width=max(1, s // 14))
    pts = [
        (s * 0.14, s * 0.5),
        (s * 0.36, s * 0.5),
        (s * 0.46, s * 0.26),
        (s * 0.58, s * 0.74),
        (s * 0.68, s * 0.5),
        (s * 0.86, s * 0.5),
    ]
    d.line(pts, fill=(*bright, A), width=w, joint="curve")


def _draw_bluetooth(d: ImageDraw.ImageDraw, s: int, bright: RGB, dim: RGB) -> None:
    # the Bluetooth rune (ᛒ) as one continuous stroke: mast + two triangles +
    # the two crossing diagonals meeting at the centre.
    w = max(1, s // 9)
    pts = [
        (0.30 * s, 0.32 * s),  # lower-left cross start
        (0.70 * s, 0.68 * s),  # lower-right triangle point
        (0.50 * s, 0.90 * s),  # mast bottom
        (0.50 * s, 0.10 * s),  # mast top
        (0.70 * s, 0.32 * s),  # upper-right triangle point
        (0.30 * s, 0.68 * s),  # upper-left cross end
    ]
    d.line(pts, fill=(*bright, A), width=w, joint="curve")


_DRAWERS = {
    "wifi": _draw_wifi,
    "eth": _draw_eth,
    "bluetooth": _draw_bluetooth,
    "getstarted": _draw_getstarted,
    "explore": _draw_explore,
    "controls": _draw_controls,
    "settings": _draw_settings,
    "power": _draw_power,
    "netmodes": _draw_netmodes,
    "battery": _draw_battery,
    "clock": _draw_clock,
    "clipboard": _draw_clipboard,
    "jobs": _draw_jobs,
    "dot": _draw_dot,
}

# The ~150 tool + chrome glyphs live in per-family modules under `glyphs/`
# (kept out of this file so each family stays reviewable). Fold them in beside
# the chrome drawers above; a name collision between the two is a bug.
from src.fb.glyphs import DRAWERS as _GLYPH_DRAWERS  # noqa: E402  (avoid import cycle)

for _name, _drawer in _GLYPH_DRAWERS.items():
    _DRAWERS.setdefault(_name, _drawer)
