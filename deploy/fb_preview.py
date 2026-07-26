#!/usr/bin/env python3
# CyberDeck fb HMI — ASCII preview of a screen YAML (no /dev/fb0 needed)

"""Render a screen through the real Compositor and print it as ASCII art.

The workflow rule for the deck is "fb0 memory != glass": layouts get eyeballed
here BEFORE deploying, then confirmed on-panel by a human. Run from the repo
root::

    python -m deploy.fb_preview screens/menu.yaml [--cols 96]

Luminance maps to a character ramp; a rect legend lists every region so the
numbers can be checked against the picture.
"""

from __future__ import annotations

import argparse

from src.fb.loader import load_screen

RAMP = " .:-=+*#%@"


class _NullFB:
    """Just enough framebuffer for the Compositor to draw into its Canvas."""

    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height

    def blit_full(self, data: bytes) -> None:
        pass

    def blit_rect(self, x: int, y: int, w: int, h: int, data: bytes) -> None:
        pass


def preview(path: str, cols: int = 96, page: int = 0) -> str:
    from src.fb.compositor import Compositor  # after argparse: needs pillow/numpy
    from src.fb.paginate import expand, page_count

    source = load_screen(path)
    pages = page_count(source)
    screen = expand(source, page)  # grid -> concrete tiles for this page
    comp = Compositor(_NullFB(*screen.size))
    comp.render(screen)
    # Terminal cells are ~2x taller than wide; halve the row count to compensate.
    rows = max(1, round(cols * screen.size[1] / screen.size[0] / 2))
    gray = comp.canvas.img.resize((cols, rows)).convert("L")
    lines = [
        "".join(
            RAMP[min(gray.getpixel((x, y)) * len(RAMP) // 256, len(RAMP) - 1)] for x in range(cols)
        )
        for y in range(rows)
    ]
    legend = [
        f"  {r.id:<12} rect={r.rect} z={r.z} "
        f"{'fill=' + r.fill if r.fill else 'image=' + r.image if r.image else 'transparent'}"
        f"{'  text=' + repr(r.text['value']) if r.text else ''}"
        f"{'  touch=' + r.touch['action'] if r.touch else ''}"
        for r in screen.regions
    ]
    page_note = f"  page {min(page, pages - 1) + 1}/{pages}" if pages > 1 else ""
    header = (
        f"{screen.id}  {screen.size[0]}x{screen.size[1]}  background={screen.background}{page_note}"
    )
    return "\n".join(
        [
            header,
            "+" + "-" * cols + "+",
            *[f"|{ln}|" for ln in lines],
            "+" + "-" * cols + "+",
            *legend,
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="ASCII-preview an fb HMI screen YAML")
    parser.add_argument("screen", help="path to the screen YAML")
    parser.add_argument("--cols", type=int, default=96, help="preview width in characters")
    parser.add_argument("--page", type=int, default=0, help="grid page to render (0-based)")
    args = parser.parse_args()
    print(preview(args.screen, args.cols, args.page))


if __name__ == "__main__":
    main()
