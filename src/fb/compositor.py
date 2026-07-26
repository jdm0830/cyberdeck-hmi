# CyberDeck framebuffer HMI — screen compositor

"""Paint a resolved :class:`~src.fb.models.ScreenDef` onto the panel.

The compositor owns a :class:`~src.fb.canvas.Canvas` sized to the framebuffer
and offers two paths:

- :meth:`Compositor.render` — full frame: background, then every region in
  ``z`` order (stable, so ties keep YAML order), then one ``blit_full``.
- :meth:`Compositor.render_region` — dirty update: repaint just one region's
  box (background + every overlapping region, clipped, so stacking stays
  correct) and ``blit_rect`` only those bytes across the slow SPI bus.

Region content: ``fill`` is a solid colour via
:func:`~src.fb.colors.resolve_color`; ``image`` is an asset under the assets
root that MUST match the region size exactly (a wrong-size asset is a config
bug — fail loudly, don't scale); neither means transparent (the background or
lower regions show through). ``text`` draws on top of the fill (or straight on
transparent), clipped to the region box. Regions are clipped to the canvas
bounds.

Fonts: DejaVuSans via ``ImageFont.truetype`` (the deck ships
``/usr/share/fonts/truetype/dejavu/``), falling back to Pillow's scalable
built-in when no TTF is found; cached per size. A text region may ask for
``mono: true`` instead, which borrows the terminal's fixed-width font and lays
the string out on its cell grid.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from src.fb.canvas import Canvas
from src.fb.colors import resolve_color
from src.fb.models import RegionDef, ScreenDef

Box = tuple[int, int, int, int]  # (left, top, right, bottom), right/bottom exclusive

_REPO_ROOT = Path(__file__).resolve().parents[2]

_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",  # deck (Debian/Armbian)
    "DejaVuSans.ttf",  # let Pillow search the system font dirs
)
_font_cache: dict[int, ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}


def _load_mono(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """The terminal's fixed-width font, so a ``mono`` region shares its cell grid."""
    from src.fb.terminal import _load_mono as load

    return load(size)


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """DejaVuSans at *size*, else fontconfig, else Pillow's built-in. Cached."""
    font = _font_cache.get(size)
    if font is None:
        for candidate in _FONT_CANDIDATES:
            try:
                font = ImageFont.truetype(candidate, size)
                break
            except OSError:
                continue
        else:
            font = _fc_sans(size) or ImageFont.load_default(size)
        _font_cache[size] = font
    return font


def _fc_sans(size: int) -> ImageFont.FreeTypeFont | None:
    """Ask fontconfig for DejaVu Sans (dev boxes that don't use the Debian path).

    Worth the detour rather than dropping to Pillow's built-in: the screens label
    themselves with symbols (``☂``, ``◈``, ``⌫``) that DejaVu has and the built-in
    renders as identical tofu boxes — so a preview rendered off-deck would lie
    about exactly the thing a preview is for.
    """
    import subprocess

    try:
        out = subprocess.run(
            ["fc-match", "DejaVu Sans", "--format=%{file}"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        path = out.stdout.strip()
        if path:
            return ImageFont.truetype(path, size)
    except (OSError, ValueError):
        pass
    return None


class Compositor:
    """ScreenDef -> Canvas -> framebuffer blits (full or dirty-rect)."""

    def __init__(
        self,
        fb,  # noqa: ANN001 — FrameBuffer or any .width/.height/.blit_full/.blit_rect
        prefs: dict[str, str] | None = None,
        assets_dir: str | Path = _REPO_ROOT / "assets",
    ) -> None:
        self.fb = fb
        self.prefs = prefs
        self.assets_dir = Path(assets_dir)
        self.canvas = Canvas(fb.width, fb.height)

    # --- public API ---------------------------------------------------------

    def render(self, screen: ScreenDef) -> None:
        """Full render: background + all regions by ``z``, then ``blit_full``."""
        bounds = self._bounds()
        self._paint(screen, bounds)
        self.fb.blit_full(self.canvas.to_rgb565())

    def render_overlay(self, regions: list[RegionDef], box: Box) -> None:
        """Paint *regions* over the current frame (no background clear) and blit.

        Used for modals: the underlying screen stays in the canvas, and only the
        overlay's bounding *box* is repainted and pushed to the panel. Regions
        are painted in ``z`` order and clipped to *box*.
        """
        for region in sorted(regions, key=lambda r: r.z):
            self._paint_region(region, box)
        left, top, right, bottom = box
        self.fb.blit_rect(left, top, right - left, bottom - top, self.canvas.to_rgb565(box))

    def paint_region(self, screen: ScreenDef, region_id: str) -> Box | None:
        """Repaint *region_id*'s box into the canvas **without** blitting.

        Returns the clipped box (or None if off-canvas). The caller pushes pixels
        itself — used for focus moves, which coalesce several regions into one
        full-width blit (partial-width blits at nav-autorepeat rates flood the
        fbtft SPI path and wedge the kernel).
        """
        region = next((r for r in screen.regions if r.id == region_id), None)
        if region is None:
            raise ValueError(f"screen '{screen.id}': no region '{region_id}'")
        box = _intersect(_rect_box(region), self._bounds())
        if box is None:
            return None
        self._paint(screen, box)
        return box

    def render_region(self, screen: ScreenDef, region_id: str) -> None:
        """Dirty update: repaint *region_id*'s box and ``blit_rect`` only it.

        The box is repainted from scratch (background + every region that
        overlaps it, in ``z`` order, clipped to the box) so overlapping
        content stays correct — then only those bytes hit the framebuffer.
        """
        region = next((r for r in screen.regions if r.id == region_id), None)
        if region is None:
            raise ValueError(f"screen '{screen.id}': no region '{region_id}'")
        box = _intersect(_rect_box(region), self._bounds())
        if box is None:  # fully off-canvas — nothing visible to update
            return
        self._paint(screen, box)
        left, top, right, bottom = box
        self.fb.blit_rect(left, top, right - left, bottom - top, self.canvas.to_rgb565(box))

    # --- painting -------------------------------------------------------------

    def _bounds(self) -> Box:
        return (0, 0, self.canvas.width, self.canvas.height)

    def _paint(self, screen: ScreenDef, clip: Box) -> None:
        """Background + regions in stable ``z`` order, clipped to *clip*."""
        left, top, right, bottom = clip
        bg = resolve_color(screen.background, self.prefs)
        self.canvas.fill_rect(left, top, right - left, bottom - top, bg)
        for region in sorted(screen.regions, key=lambda r: r.z):
            self._paint_region(region, clip)

    def _paint_region(self, region: RegionDef, clip: Box) -> None:
        box = _intersect(_rect_box(region), clip)
        if box is None:
            return  # off-clip — nothing visible
        left, top, right, bottom = box
        if region.fill is not None:
            color = resolve_color(region.fill, self.prefs)
            self.canvas.fill_rect(left, top, right - left, bottom - top, color)
        elif region.image is not None:
            x, y, w, h = region.rect  # type: ignore[misc]  # _rect_box guarantees it
            img = Image.open(self.assets_dir / str(region.image)).convert("RGB")
            if img.size != (w, h):
                raise ValueError(
                    f"region '{region.id}': image '{region.image}' is "
                    f"{img.size[0]}x{img.size[1]}, rect needs {w}x{h}"
                )
            if box != (x, y, x + w, y + h):
                img = img.crop((left - x, top - y, right - x, bottom - y))
            self.canvas.paste(left, top, img)
        if region.icon is not None:
            self._paint_icon(region, box)
        if region.text is not None:
            self._paint_text(region, box)

    def _paint_icon(self, region: RegionDef, box: Box) -> None:
        """Draw the region's icon, centred in its rect and clipped to *box*."""
        from src.fb import icons

        spec = region.icon or {}
        x, y, w, h = region.rect  # type: ignore[misc]  # _rect_box guarantees it
        size = int(spec.get("size") or min(w, h))
        img = icons.render(
            str(spec["name"]),
            str(spec.get("state", "on")),
            size,
            self.prefs,
            color=spec.get("color"),
            frame=int(spec.get("frame", 0)),
        )
        # centre the icon within the region
        ix, iy = x + (w - size) // 2, y + (h - size) // 2
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        layer.paste(img, (ix - x, iy - y), img)
        left, top, right, bottom = box
        if box != (x, y, x + w, y + h):
            layer = layer.crop((left - x, top - y, right - x, bottom - y))
        self.canvas.paste(left, top, layer, alpha=True)

    def _paint_text(self, region: RegionDef, box: Box) -> None:
        """Draw the region's text, aligned within its rect and clipped to *box*.

        Text renders into a region-sized RGBA layer first so glyphs that
        overhang the rect are clipped instead of bleeding into neighbours,
        then alpha-pastes so the fill/background stays visible around them.

        ``mono`` switches to the terminal's fixed-width font *and* to cell-grid
        placement: width comes from the advance rather than the ink bbox, and the
        glyphs are drawn at the region origin rather than shrink-wrapped to their
        ink. Shrink-wrapping would slide the string sideways whenever it happened
        to start with a space and bob it up and down as ascenders came and went —
        fine for a label, fatal for anything positioning a caret by column (see
        :mod:`src.fb.editline`).
        """
        spec = region.text or {}
        value = spec["value"]
        if not value:
            return
        x, y, w, h = region.rect  # type: ignore[misc]  # _rect_box guarantees it
        color = resolve_color(spec.get("color", "text"), self.prefs)
        size = spec.get("size", 14)
        mono = bool(spec.get("mono"))
        font = _load_mono(size) if mono else _load_font(size)
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        bb = draw.textbbox((0, 0), value, font=font)
        if mono:
            tw, th = int(font.getlength(value)), h  # th == h -> valign is a no-op
            dx, dy = 0, 0
        else:
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            dx, dy = bb[0], bb[1]
        align = spec.get("align", "left")
        valign = spec.get("valign", "middle")
        tx = 0 if align == "left" else (w - tw) // 2 if align == "center" else w - tw
        ty = 0 if valign == "top" else (h - th) // 2 if valign == "middle" else h - th
        draw.text((tx - dx, ty - dy), value, font=font, fill=(*color, 255))
        left, top, right, bottom = box
        if box != (x, y, x + w, y + h):
            layer = layer.crop((left - x, top - y, right - x, bottom - y))
        self.canvas.paste(left, top, layer, alpha=True)


def _rect_box(region: RegionDef) -> Box:
    """The region's rect as a Box; loud failure if anchors weren't resolved."""
    if region.rect is None:
        raise ValueError(
            f"region '{region.id}': rect unresolved — load via "
            "src.fb.loader.load_screen or call ScreenDef.resolve()"
        )
    x, y, w, h = region.rect
    return (x, y, x + w, y + h)


def _intersect(a: Box, b: Box) -> Box | None:
    """The overlap of two boxes, or None when they don't intersect."""
    left, top = max(a[0], b[0]), max(a[1], b[1])
    right, bottom = min(a[2], b[2]), min(a[3], b[3])
    if right <= left or bottom <= top:
        return None
    return (left, top, right, bottom)
