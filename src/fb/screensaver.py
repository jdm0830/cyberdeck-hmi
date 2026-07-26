# CyberDeck framebuffer HMI — idle screensaver (Matrix rain / Jack)

"""Take over the panel after a period with no input, and give it back on any.

Two pieces:

- :class:`RainField` is the renderer lifted out of ``deploy/fb_matrix.py`` (the
  set piece that was proven on glass): green Matrix rain with a per-glyph
  brightness gradient, optionally seen *through* the Jack (DEF CON skull)
  silhouette from ``assets/jack.png``.
- :class:`Screensaver` is the controller the runtime drives: it decides when to
  trip from :class:`~src.services.prefs.ScreensaverConfig`, dims the backlight,
  paints frames at a deliberately modest :data:`FPS`, and restores the
  brightness when it stops (the runtime repaints whatever was underneath).

Why the frame rate is capped: ``fbtft`` transmits to the SPI panel on a
workqueue, so pushing frames faster than the panel drains them floods that queue
and hard-hangs the kernel. Full-frame blits are the safe write shape (one
``pwrite``), but the rain still runs at :data:`FPS`, not as fast as it can — the
panel is a screensaver, not a benchmark.
"""

from __future__ import annotations

import contextlib
import glob
import logging
import math
import random
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw, ImageFont

if TYPE_CHECKING:
    from src.services.backlight import Backlight
    from src.services.prefs import ScreensaverConfig

logger = logging.getLogger(__name__)

RGB = tuple[int, int, int]

FPS = 10.0  # rain frames per second (see the module docstring)
UNBLANK_INTERVAL = 5.0  # keep the console blank timer from powering the panel off
RAIN_SIZE = 15  # glyph size; cell geometry derives from it

# A faint green field behind the rain so the Jack cutouts (eyes, smile) read as
# holes rather than blending into a pure-black background.
FIELD: RGB = (0, 18, 7)
BLACK: RGB = (0, 0, 0)

_CJK_FONTS = (
    "/usr/share/fonts/opentype/noto/NotoSansMonoCJK*.otf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
)
_KATAKANA = [chr(c) for c in range(0xFF66, 0xFF9E)] + list("0123456789")
_ASCII_GLYPHS = list("0123456789ABCDEF<>[]{}/*=+$#@!?")


def _glob_font(patterns: tuple[str, ...]) -> str | None:
    for pattern in patterns:
        for path in sorted(glob.glob(pattern)):
            return path
    return None


def rain_font(
    size: int = RAIN_SIZE,
) -> tuple[ImageFont.FreeTypeFont | ImageFont.ImageFont, list[str]]:
    """The rain font and the charset it can actually draw.

    Half-width katakana when a CJK font is installed (the authentic look), else
    the terminal's mono font with an ASCII/symbol charset — never tofu.
    """
    path = _glob_font(_CJK_FONTS)
    if path is not None:
        try:
            return ImageFont.truetype(path, size, index=0), list(_KATAKANA)
        except OSError:
            logger.warning("CJK font at %s unusable; falling back to mono", path)
    from src.fb.terminal import _load_mono

    return _load_mono(size), list(_ASCII_GLYPHS)


def green(level: int) -> RGB:
    """Trail colour by distance from the head: white-hot, bright, then fading."""
    if level == 0:
        return (200, 255, 205)
    if level == 1:
        return (90, 255, 130)
    t = max(0.08, 1.0 - level / 12.0)
    g = int(40 + 200 * t)
    return (0, g, int(g * 0.30))


def make_jack_mask(width: int, height: int) -> Image.Image:
    """Procedural Jack: round face + crossbones (rain), eyes/smile cut to black.

    The fallback for when ``assets/jack.png`` is missing — the real logo cutout
    is always preferred (see :func:`load_jack_mask`).
    """
    mask = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(mask)
    cx, cy = width // 2, height // 2
    radius = int(min(width, height) * 0.30)

    def bone(angle: float) -> None:
        shaft_w = max(6, int(radius * 0.20))
        bulb_r = shaft_w
        length = int(math.hypot(width, height))
        bh = bulb_r * 4
        img = Image.new("L", (length, bh), 0)
        bd = ImageDraw.Draw(img)
        midy = bh // 2
        bd.rounded_rectangle(
            [bulb_r, midy - shaft_w // 2, length - bulb_r, midy + shaft_w // 2],
            radius=shaft_w // 2,
            fill=255,
        )
        for xc in (bulb_r + 2, length - bulb_r - 2):
            for dy in (-(shaft_w // 2), shaft_w // 2):
                bd.ellipse(
                    [xc - bulb_r, midy + dy - bulb_r, xc + bulb_r, midy + dy + bulb_r], fill=255
                )
        img = img.rotate(angle, expand=True, resample=Image.BICUBIC)
        mask.paste(255, (cx - img.width // 2, cy - img.height // 2), img)

    # Follow the panel diagonal (~37° on 320x240) so the bones run corner to
    # corner rather than crossing at a square 90°.
    diag = math.degrees(math.atan2(height, width))
    bone(diag)
    bone(-diag)
    draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=255)

    eye_r, eox, eoy = int(radius * 0.15), int(radius * 0.38), int(radius * 0.28)
    for ex in (cx - eox, cx + eox):
        draw.ellipse([ex - eye_r, cy - eoy - eye_r, ex + eye_r, cy - eoy + eye_r], fill=0)
    draw.arc(
        [
            cx - int(radius * 0.6),
            cy - int(radius * 0.22),
            cx + int(radius * 0.6),
            cy + int(radius * 0.55),
        ],
        start=25,
        end=155,
        fill=0,
        width=max(5, int(radius * 0.13)),
    )
    return mask


def load_jack_mask(width: int, height: int, assets_dir: Path | str) -> Image.Image:
    """The Jack silhouette as an L mask (255 = rain shows through).

    ``assets/jack.png`` may be a bright skull on black *or* a black plate with a
    transparent cutout; both are detected. Missing or unreadable falls back to
    :func:`make_jack_mask` — the screensaver never fails to start over an asset.
    """
    path = Path(assets_dir) / "jack.png"
    try:
        if path.exists():
            image = Image.open(path).convert("RGBA").resize((width, height))
            alpha = image.split()[3]
            if alpha.getextrema()[0] < 250:  # real transparency: the cutout is the rain
                return alpha.point(lambda v: 255 if v < 128 else 0)
            return image.convert("L").point(lambda v: 255 if v > 90 else 0)
    except OSError as exc:
        logger.warning("Jack asset at %s unreadable (%s); using the procedural skull", path, exc)
    return make_jack_mask(width, height)


class RainField:
    """Matrix rain over a fixed grid; :meth:`step` advances one frame."""

    def __init__(
        self,
        width: int,
        height: int,
        *,
        mask: Image.Image | None = None,
        rng: random.Random | None = None,
        font_size: int = RAIN_SIZE,
    ) -> None:
        self.width, self.height = width, height
        self.mask = mask
        self.rng = rng or random.Random(1337)
        self.font, self.charset = rain_font(font_size)
        self.cell_w = max(9, int(self.font.getlength(self.charset[0])) + 1)
        self.cell_h = font_size + 3
        self.cols = max(1, width // self.cell_w)
        self.rows = max(1, height // self.cell_h + 2)
        self._tiles: dict[tuple[str, int], Image.Image] = {}
        self._rain = Image.new("RGB", (width, height), FIELD)
        self._black = Image.new("RGB", (width, height), BLACK)
        self.heads = [self.rng.randint(-self.rows, 0) * 1.0 for _ in range(self.cols)]
        self.speeds = [self.rng.uniform(0.25, 0.7) for _ in range(self.cols)]
        self.lengths = [self.rng.randint(6, self.rows) for _ in range(self.cols)]
        self.chars = [
            [self.rng.choice(self.charset) for _ in range(self.rows)] for _ in range(self.cols)
        ]

    def _tile(self, char: str, level: int) -> Image.Image:
        """One pre-rendered glyph cell, cached per (char, trail position)."""
        tile = self._tiles.get((char, level))
        if tile is None:
            tile = Image.new("RGB", (self.cell_w, self.cell_h), FIELD)
            ImageDraw.Draw(tile).text((0, 0), char, font=self.font, fill=green(level))
            self._tiles[(char, level)] = tile
        return tile

    def step(self) -> Image.Image:
        """Advance every column one tick and return the composed frame."""
        self._rain.paste(FIELD, (0, 0, self.width, self.height))
        for col in range(self.cols):
            head = self.heads[col]
            for i in range(self.lengths[col]):
                row = int(head) - i
                if 0 <= row < self.rows:
                    if self.rng.random() < 0.03:
                        self.chars[col][row] = self.rng.choice(self.charset)
                    self._rain.paste(
                        self._tile(self.chars[col][row], i), (col * self.cell_w, row * self.cell_h)
                    )
            self.heads[col] += self.speeds[col]
            if head - self.lengths[col] > self.rows:  # column ran off: respawn it
                self.heads[col] = self.rng.uniform(-self.rows, 0)
                self.speeds[col] = self.rng.uniform(0.25, 0.7)
                self.lengths[col] = self.rng.randint(6, self.rows)
        if self.mask is None:
            return self._rain
        return Image.composite(self._rain, self._black, self.mask)


class Screensaver:
    """Trip on idle, paint rain, restore the panel on any input.

    The runtime owns the decision to call :meth:`start` (it knows about modals
    and how long input has been quiet); this class owns everything after that.
    """

    def __init__(
        self,
        fb,  # noqa: ANN001 — FrameBuffer or any .width/.height/.blit_full/.unblank
        cfg: ScreensaverConfig,
        *,
        assets_dir: Path | str | None = None,
        backlight: Backlight | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self.fb = fb
        self.cfg = cfg
        self.assets_dir = Path(assets_dir) if assets_dir is not None else None
        self.backlight = backlight
        self.rng = rng
        self.active = False
        self.field: RainField | None = None
        self._saved_percent: int | None = None
        self._next_frame = 0.0
        self._next_unblank = 0.0

    @property
    def enabled(self) -> bool:
        return self.cfg.enabled

    @property
    def idle_seconds(self) -> float:
        return float(self.cfg.idle_seconds)

    def start(self, now: float) -> None:
        """Dim the backlight and paint the first frame."""
        if self.active or not self.enabled:
            return
        self.active = True
        self._dim()
        if self.field is None:
            mask = None
            if self.cfg.mode == "skull":
                assets = self.assets_dir if self.assets_dir is not None else Path("assets")
                mask = load_jack_mask(self.fb.width, self.fb.height, assets)
            self.field = RainField(self.fb.width, self.fb.height, mask=mask, rng=self.rng)
        self._next_frame = now
        self._next_unblank = now
        self.tick(now)

    def tick(self, now: float) -> None:
        """Paint the next rain frame if one is due, and keep the panel awake."""
        if not self.active or self.field is None:
            return
        if now >= self._next_unblank:
            self.fb.unblank()
            self._next_unblank = now + UNBLANK_INTERVAL
        if now < self._next_frame:
            return
        self._next_frame = now + 1.0 / FPS
        frame = self.field.step()
        self.fb.blit_full(to_rgb565(frame))

    def stop(self) -> None:
        """Restore the brightness. The caller repaints what was underneath."""
        if not self.active:
            return
        self.active = False
        self._restore()

    # --- backlight ------------------------------------------------------------

    def _dim(self) -> None:
        if self.backlight is None:
            return
        try:
            self._saved_percent = self.backlight.percent()
            self.backlight.set_percent(self.cfg.dim_percent)
        except OSError:  # read-only backlight — the rain is still the screensaver
            self._saved_percent = None

    def _restore(self) -> None:
        if self.backlight is None or self._saved_percent is None:
            return
        with contextlib.suppress(OSError):  # read-only backlight: nothing to restore
            self.backlight.set_percent(self._saved_percent)
        self._saved_percent = None


def to_rgb565(image: Image.Image) -> bytes:
    import numpy as np

    a = np.asarray(image, dtype=np.uint16)
    return (
        (((a[:, :, 0] >> 3) << 11) | ((a[:, :, 1] >> 2) << 5) | (a[:, :, 2] >> 3))
        .astype("<u2")
        .tobytes()
    )
