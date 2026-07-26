# CyberDeck framebuffer HMI — drawing surface

"""A Pillow-backed RGB canvas with vectorised RGB565 export.

The compositor draws regions into a :class:`Canvas` (fills now, images/text
later — all free from Pillow), then exports either the whole surface or a single
region box to RGB565 bytes for :class:`~src.fb.framebuffer.FrameBuffer`.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

Color = tuple[int, int, int] | str
Box = tuple[int, int, int, int]  # (left, top, right, bottom), right/bottom exclusive


class Canvas:
    """An RGB drawing surface sized to the screen."""

    def __init__(self, width: int, height: int, bg: Color = (0, 0, 0)) -> None:
        self.width = width
        self.height = height
        self.img = Image.new("RGB", (width, height), bg)
        self.draw = ImageDraw.Draw(self.img)

    def fill_rect(self, x: int, y: int, w: int, h: int, color: Color) -> None:
        """Fill a solid ``w x h`` rectangle at (x, y)."""
        if w <= 0 or h <= 0:
            return
        self.draw.rectangle((x, y, x + w - 1, y + h - 1), fill=color)

    def paste(self, x: int, y: int, image: Image.Image, *, alpha: bool = False) -> None:
        """Paste an (already correctly-sized) image at (x, y).

        With ``alpha=True`` the image's own alpha channel masks the paste, so
        transparent pixels leave the canvas untouched (used for text layers).
        """
        self.img.paste(image, (x, y), image if alpha else None)

    def to_rgb565(self, box: Box | None = None) -> bytes:
        """Export the surface (or a ``box``) as little-endian RGB565 bytes."""
        img = self.img if box is None else self.img.crop(box)
        arr = np.asarray(img, dtype=np.uint16)  # H x W x 3, widened to avoid overflow
        r = (arr[:, :, 0] >> 3) << 11
        g = (arr[:, :, 1] >> 2) << 5
        b = arr[:, :, 2] >> 3
        return (r | g | b).astype("<u2").tobytes()
