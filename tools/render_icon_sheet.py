#!/usr/bin/env python3
# CyberDeck framebuffer HMI — icon contact-sheet preview

"""Render every drawn glyph to one PNG for off-deck eyeball review.

The panel's own memory is not the glass (the project's hard-won rule: fb0 bytes
lie about how a thing actually looks on the ILI9341), so new glyphs are gated by
looking at a rendered sheet before they ship, and the glass confirms. This
harness lays out all of :func:`src.fb.icons.icon_names` at the sizes the UI
actually uses — 16px (dense lists / status bar) and 28px (tiles) — on the panel
background, each with its catalogue hue so the sheet shows the real two-tone
read, not a debug mono-fill.

    python -m tools.render_icon_sheet [out.png] [--cols N] [--scale K]

The default output is ``docs/icon-sheet.png``. ``--scale`` upsamples the whole
sheet (nearest) so the pixel art is legible on a normal display.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from src.fb import icons
from src.fb.colors import DEFAULT_COLORS, resolve_color
from src.tooldata import load_categories

SIZES = (16, 28)
CELL_W = 132
CELL_H = 58
PAD = 10


def _hues() -> dict[str, str]:
    """glyph-name -> the hue it is drawn with in the real UI (else its default)."""
    hues: dict[str, str] = {}
    for cat in load_categories():
        if cat.icon:
            hues.setdefault(cat.icon, cat.hue or "accent")
        for tool in cat.tools:
            glyph = cat.icon_for(tool)
            if glyph:
                hues.setdefault(glyph, cat.hue_for(tool) or "accent")
    return hues


def render_sheet(cols: int = 6, scale: int = 3) -> Image.Image:
    names = sorted(icons.icon_names())
    hues = _hues()
    rows = (len(names) + cols - 1) // cols
    bg = resolve_color("bg")
    surface = resolve_color("surface")
    muted = resolve_color("muted")
    sheet = Image.new("RGB", (cols * CELL_W, rows * CELL_H + PAD), bg)
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.load_default()
    except OSError:  # pragma: no cover - font always present in practice
        font = None

    for i, name in enumerate(names):
        row, col = divmod(i, cols)
        x0 = col * CELL_W + PAD
        y0 = row * CELL_H + PAD
        draw.rectangle((x0, y0, x0 + CELL_W - PAD, y0 + CELL_H - PAD), fill=surface)
        hue = hues.get(name)
        cx = x0 + 6
        for size in SIZES:
            glyph = icons.render(name, "on", size, color=hue)
            sheet.paste(glyph, (cx, y0 + (CELL_H - PAD - size) // 2), glyph)
            cx += size + 6
        if font is not None:
            draw.text((x0 + 4, y0 + CELL_H - PAD - 11), name[:18], fill=muted, font=font)

    if scale > 1:
        sheet = sheet.resize((sheet.width * scale, sheet.height * scale), Image.NEAREST)
    return sheet


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", nargs="?", default="docs/icon-sheet.png")
    parser.add_argument("--cols", type=int, default=6)
    parser.add_argument("--scale", type=int, default=3)
    args = parser.parse_args()
    # Keep the sheet's palette deterministic regardless of any saved override.
    assert "bg" in DEFAULT_COLORS
    sheet = render_sheet(cols=args.cols, scale=args.scale)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    print(f"wrote {out} ({sheet.width}x{sheet.height}, {len(icons.icon_names())} glyphs)")


if __name__ == "__main__":
    main()
