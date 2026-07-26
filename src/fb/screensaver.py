# CyberDeck framebuffer HMI — Matrix rain / Jack (idle screensaver + boot splash)

"""Take over the panel after a period with no input, and give it back on any.

Three pieces:

- :class:`RainField` is the renderer lifted out of ``deploy/fb_matrix.py`` (the
  set piece that was proven on glass): green Matrix rain with a per-glyph
  brightness gradient, optionally seen *through* the Jack (DEF CON skull)
  silhouette from ``assets/jack.png``.
- :class:`Screensaver` is the controller the runtime drives: it decides when to
  trip from :class:`~src.services.prefs.ScreensaverConfig`, dims the backlight,
  paints frames at a deliberately modest :data:`FPS`, and restores the
  brightness when it stops (the runtime repaints whatever was underneath).
- :func:`play_boot_splash` runs the same rain *once*, at full brightness, over
  the gap between the HMI starting and its first screen appearing. It is the
  only part of this module that blocks; it is skippable for exactly that reason.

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
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PIL import Image, ImageDraw, ImageFont

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.services.backlight import Backlight
    from src.services.prefs import BootSplashConfig, ScreensaverConfig

logger = logging.getLogger(__name__)

RGB = tuple[int, int, int]

FPS = 10.0  # rain frames per second (see the module docstring)
UNBLANK_INTERVAL = 5.0  # keep the console blank timer from powering the panel off
RAIN_SIZE = 15  # glyph size; cell geometry derives from it

# The Jack asset, found relative to the repo rather than the cwd (the compositor
# resolves its assets the same way) — a service's WorkingDirectory shouldn't
# decide whether the skull renders or silently falls back to the procedural one.
ASSETS_DIR = Path(__file__).resolve().parents[2] / "assets"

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
        warm: bool = False,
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
        # Columns normally start *above* the panel and rain in, which is right
        # for the screensaver: nobody is watching its first second. A ``warm``
        # field starts mid-fall instead, so the boot splash opens in a storm
        # rather than on an empty grid it is far too short-lived to ever fill.
        highest = self.rows if warm else 0
        self.heads = [self.rng.randint(-self.rows, highest) * 1.0 for _ in range(self.cols)]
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


def _rain_for(
    fb,  # noqa: ANN001 — anything with .width/.height
    mode: str,
    *,
    assets_dir: Path | str | None = None,
    rng: random.Random | None = None,
    warm: bool = False,
) -> RainField:
    """A panel-sized :class:`RainField` for *mode* (``skull`` adds the Jack mask)."""
    mask = None
    if mode == "skull":
        assets = ASSETS_DIR if assets_dir is None else Path(assets_dir)
        mask = load_jack_mask(fb.width, fb.height, assets)
    return RainField(fb.width, fb.height, mask=mask, rng=rng, warm=warm)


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
            self.field = _rain_for(self.fb, self.cfg.mode, assets_dir=self.assets_dir, rng=self.rng)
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


# ── boot splash ──────────────────────────────────────────────────────────────


def play_boot_splash(
    fb,  # noqa: ANN001 — FrameBuffer or any .width/.height/.blit_full/.unblank
    cfg: BootSplashConfig,
    *,
    reader: Any | None = None,
    assets_dir: Path | str | None = None,
    time_fn: Callable[[], float] | None = None,
    sleep_fn: Callable[[float], None] | None = None,
    rng: random.Random | None = None,
) -> bool:
    """Rain over the panel while the HMI comes up. True if it ran to its end.

    Called once from :func:`src.fb.runtime.main`, immediately before the first
    screen is painted, so the panel goes rain → menu instead of black → menu.
    Two rules it must keep:

    - **Skippable.** Any input at all ends it on the next frame — nobody wants
      to sit through an animation twice. The event that skips it is consumed
      rather than acted on, the same bargain as waking the screensaver.
    - **The screensaver's frame budget** (:data:`FPS`), not the rain's. The
      field composes an order of magnitude faster than that, but ``fbtft`` hangs
      the kernel when frames arrive quicker than the SPI panel drains them, and
      boot is the worst imaginable moment to discover it.

    The field is seeded ``warm`` so the splash opens in a storm: from a bare
    grid, a two-second splash would be over before the first columns reached the
    bottom of the panel. Pre-*stepping* it instead would work too, but the frames
    thrown away would be black panel time — exactly what this is here to remove.
    """
    if not cfg.enabled:
        return False
    clock = time_fn or time.monotonic
    nap = sleep_fn or time.sleep
    field = _rain_for(fb, cfg.mode, assets_dir=assets_dir, rng=rng, warm=True)
    period = 1.0 / FPS
    deadline = clock() + cfg.seconds
    while clock() < deadline:
        fb.unblank()
        fb.blit_full(to_rgb565(field.step()))
        if _splash_wait(reader, period, clock, nap):
            logger.info("boot splash skipped")
            return False
    return True


def _splash_wait(
    reader: Any | None,
    period: float,
    clock: Callable[[], float],
    nap: Callable[[float], None],
) -> bool:
    """Burn one frame period; True if the user pressed, tapped or nudged anything.

    The reader's own poll timeout does the waiting when it can, so a skip lands
    on the very next frame rather than after a full fixed sleep. What it must
    *not* do is pace the loop on its own: :meth:`~src.fb.input.InputReader.poll`
    returns instantly when it has no device registered, which at boot is a live
    possibility (``deck-input.service`` comes up late, and on this deck an
    ordering cycle can stop it coming up at all) — and an unpaced full-frame blit
    loop is precisely the fbtft SPI flood that hard-hangs this kernel. So
    whatever the poll didn't wait out, we sleep.
    """
    started = clock()
    if reader is not None and reader.poll(timeout=period):
        return True
    remaining = period - (clock() - started)
    if remaining > 0:
        nap(remaining)
    return False


def to_rgb565(image: Image.Image) -> bytes:
    import numpy as np

    a = np.asarray(image, dtype=np.uint16)
    return (
        (((a[:, :, 0] >> 3) << 11) | ((a[:, :, 1] >> 2) << 5) | (a[:, :, 2] >> 3))
        .astype("<u2")
        .tobytes()
    )
