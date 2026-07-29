# CyberDeck framebuffer HMI — drawing surface

"""A Pillow-backed RGB canvas with vectorised RGB565 export.

The compositor draws regions into a :class:`Canvas` (fills now, images/text
later — all free from Pillow), then exports either the whole surface or a single
region box to RGB565 bytes for :class:`~src.fb.framebuffer.FrameBuffer`.
"""

from __future__ import annotations

from PIL import Image, ImageDraw

# numpy is NOT imported at module level. On the deck it is ~0.8s of cold reads on
# its own, and boot-time I/O contention inflates that roughly 17x — it was a large
# part of a 34s gap between fb-hmi.service starting and the first pixel appearing,
# during which the panel showed scrolling boot text. Nothing about the first paint
# needs it: the pure-Python packer below produces byte-identical output at ~31 fps
# on the deck (vs numpy's ~116 fps), and the SPI panel is slower than either.
#
# start_numpy_preload() pulls it in on a background thread once the UI is up, and
# to_rgb565 switches over as soon as it lands.
_np: object | None = None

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
        if _np is not None:
            np = _np
            arr = np.asarray(img, dtype=np.uint16)  # HxWx3, widened to avoid overflow
            r = (arr[:, :, 0] >> 3) << 11
            g = (arr[:, :, 1] >> 2) << 5
            b = arr[:, :, 2] >> 3
            return (r | g | b).astype("<u2").tobytes()
        return pack_rgb565(img)


def pack_rgb565(img: Image.Image) -> bytes:
    """Pure-Python RGB → little-endian RGB565. Byte-identical to the numpy path.

    Used until :func:`start_numpy_preload` has numpy in hand, so the HMI can put
    something on the panel without waiting for it.
    """
    raw = img.tobytes()  # RGB, 3 bytes per pixel
    out = bytearray(len(raw) // 3 * 2)
    i = 0
    for j in range(0, len(raw), 3):
        v = ((raw[j] & 0xF8) << 8) | ((raw[j + 1] & 0xFC) << 3) | (raw[j + 2] >> 3)
        out[i] = v & 0xFF
        out[i + 1] = v >> 8
        i += 2
    return bytes(out)


def start_numpy_preload() -> None:
    """Import numpy on a daemon thread; to_rgb565 upgrades to it when it lands."""
    import threading

    def _load() -> None:
        global _np
        try:
            import numpy
        except ImportError:
            return
        _np = numpy

    threading.Thread(target=_load, name="numpy-preload", daemon=True).start()
