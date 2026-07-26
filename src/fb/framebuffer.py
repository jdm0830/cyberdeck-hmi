# CyberDeck framebuffer HMI — raw fbdev access

"""Owns ``/dev/fb0`` and pushes RGB565 pixels to the panel.

Two write paths, both via ``os.pwrite`` (the fbtft ``write`` fops schedules the
panel update for the touched span — proven to flush by ``deploy/fbtest.py``):

- :meth:`FrameBuffer.blit_full` — one write of a whole frame (screen changes).
- :meth:`FrameBuffer.blit_rect` — a dirty rect only; on the slow SPI panel this
  is the difference between snappy and sluggish, since only changed pixels cross
  the bus. When the rect spans the full width it collapses to a single write.

Geometry is read from sysfs so nothing is hard-coded to one panel.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
from pathlib import Path

_SYS = "/sys/class/graphics/fb0"
_FBIOBLANK = 0x4611
_FB_BLANK_UNBLANK = 0


class FrameBuffer:
    """A 16bpp (RGB565) Linux framebuffer opened for read/write."""

    def __init__(self, path: str = "/dev/fb0") -> None:
        self.path = path
        self.width, self.height = self._virtual_size()
        self.stride = self._stride()
        self.bytes_per_px = 2
        self.frame_bytes = self.stride * self.height
        self.fd = os.open(path, os.O_RDWR)

    @staticmethod
    def _read_sys(name: str) -> str:
        return Path(f"{_SYS}/{name}").read_text(encoding="ascii").strip()

    def _virtual_size(self) -> tuple[int, int]:
        w, h = self._read_sys("virtual_size").split(",")
        return int(w), int(h)

    def _stride(self) -> int:
        try:
            return int(self._read_sys("stride"))
        except (OSError, ValueError):
            return self.width * 2

    def unblank(self) -> None:
        """Wake the panel (FBIOBLANK -> UNBLANK). The kernel console blank timer
        powers the fbtft panel down after idle; call this periodically so our
        direct writes stay visible on the glass."""
        with contextlib.suppress(OSError):
            fcntl.ioctl(self.fd, _FBIOBLANK, _FB_BLANK_UNBLANK)

    def blit_full(self, data: bytes) -> None:
        """Write a full frame (``stride * height`` bytes) at offset 0."""
        os.pwrite(self.fd, data, 0)

    def blit_rect(self, x: int, y: int, w: int, h: int, data: bytes) -> None:
        """Write a ``w x h`` RGB565 rect (``w*h*2`` bytes, row-major) at (x, y).

        Full-width rects are contiguous in fb memory → one write. Otherwise each
        scanline is written at its own offset.
        """
        row_len = w * self.bytes_per_px
        if x == 0 and row_len == self.stride:
            os.pwrite(self.fd, data, y * self.stride)
            return
        for r in range(h):
            off = (y + r) * self.stride + x * self.bytes_per_px
            os.pwrite(self.fd, data[r * row_len : (r + 1) * row_len], off)

    def close(self) -> None:
        with contextlib.suppress(OSError):
            os.close(self.fd)

    def __enter__(self) -> FrameBuffer:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()
