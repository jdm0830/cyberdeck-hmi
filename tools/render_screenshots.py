#!/usr/bin/env python3
# CyberDeck HMI — render doc screenshots of real screens

"""Render HMI screens to PNGs through the real compositor (no /dev/fb0 needed).

Each screen is composed exactly as it is on the panel — the same loader,
pagination and compositor the runtime uses — then scaled up NEAREST (the pixel
art is meant to be seen big) and framed in a thin bezel for the README gallery.

    python -m tools.render_screenshots [outdir]   # default: docs/img

Screens whose content is live device state (backlight, radios, interfaces) are
skipped here; the ones rendered are deterministic on any machine. Tool install
state is pinned "present" so the shots show tools in their ready state rather
than whatever happens to be installed on the build host.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

from src.fb import catalog, layout
from src.fb.colors import resolve_color
from src.fb.compositor import Compositor
from src.fb.loader import load_screen
from src.fb.models import ScreenDef
from src.fb.paginate import expand

SCALE = 3
BEZEL = 14  # px of dark frame around the scaled screen


class _NullFB:
    """Just enough framebuffer for the compositor to draw into its canvas."""

    def __init__(self, w: int, h: int) -> None:
        self.width, self.height = w, h

    def blit_full(self, data: bytes) -> None: ...
    def blit_rect(self, *a: object) -> None: ...


def _frame(img: Image.Image) -> Image.Image:
    big = img.convert("RGB").resize((img.width * SCALE, img.height * SCALE), Image.NEAREST)
    frame = Image.new("RGB", (big.width + 2 * BEZEL, big.height + 2 * BEZEL), (18, 18, 24))
    frame.paste(big, (BEZEL, BEZEL))
    # a hairline so the panel edge reads against a light or dark page
    edge = resolve_color("border")
    for x in range(frame.width):
        frame.putpixel((x, 0), edge)
        frame.putpixel((x, frame.height - 1), edge)
    for y in range(frame.height):
        frame.putpixel((0, y), edge)
        frame.putpixel((frame.width - 1, y), edge)
    return frame


def _render(screen: ScreenDef) -> Image.Image:
    comp = Compositor(_NullFB(*screen.size))
    comp.render(expand(screen, 0))
    return comp.canvas.img


def _from_yaml(name: str) -> Image.Image:
    return _render(load_screen(f"screens/{name}.yaml"))


def _from_dict(d: dict) -> Image.Image:
    return _render(ScreenDef.model_validate(layout.apply(d)).resolve())


def main() -> None:
    outdir = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/img")
    outdir.mkdir(parents=True, exist_ok=True)

    # Pin tool presence so the shots show the ready state, not the host's PATH.
    catalog._tool_present = lambda *_: True  # type: ignore[assignment]

    shots = {
        "home": _from_yaml("menu"),
        "explore": _from_yaml("explore"),
        "category-recon": _from_dict(catalog.category_screen("recon")),
        "tool-detail": _from_dict(catalog.tool_screen("recon", "recon-nmap")),
        "settings": _from_yaml("settings"),
    }
    for name, img in shots.items():
        path = outdir / f"{name}.png"
        _frame(img).save(path)
        print(f"wrote {path} ({img.size[0]}x{img.size[1]} → {SCALE}x)")


if __name__ == "__main__":
    main()
