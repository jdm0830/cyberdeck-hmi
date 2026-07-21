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
lower regions show through). Regions are clipped to the canvas bounds.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from src.fb.canvas import Canvas
from src.fb.colors import resolve_color
from src.fb.models import RegionDef, ScreenDef

Box = tuple[int, int, int, int]  # (left, top, right, bottom), right/bottom exclusive

_REPO_ROOT = Path(__file__).resolve().parents[2]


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
        if box is None or (region.fill is None and region.image is None):
            return  # off-clip, or transparent — background shows through
        left, top, right, bottom = box
        if region.fill is not None:
            color = resolve_color(region.fill, self.prefs)
            self.canvas.fill_rect(left, top, right - left, bottom - top, color)
            return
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
