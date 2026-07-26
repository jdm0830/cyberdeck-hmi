# Tests — fb HMI compositor (full render, z-order, images, dirty regions)

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from src.fb.compositor import Compositor
from src.fb.models import ScreenDef

BG = (26, 25, 36)  # "bg" #1a1924 from DEFAULT_COLORS
RED, GREEN, BLUE = "#ff0000", "#00ff00", "#0000ff"


class FakeFrameBuffer:
    """Records blits; no /dev/fb0 anywhere near these tests."""

    def __init__(self, width: int = 320, height: int = 240) -> None:
        self.width = width
        self.height = height
        self.full_blits: list[bytes] = []
        self.rect_blits: list[tuple[int, int, int, int, bytes]] = []

    def blit_full(self, data: bytes) -> None:
        self.full_blits.append(data)

    def blit_rect(self, x: int, y: int, w: int, h: int, data: bytes) -> None:
        self.rect_blits.append((x, y, w, h, data))


def region(**kw) -> dict:
    base = {"id": "r1", "rect": [0, 0, 10, 10]}
    base.update(kw)
    return base


def screen(*regions: dict, **kw) -> ScreenDef:
    data = {"id": "s", "size": [320, 240], "background": "bg", "regions": list(regions)}
    data.update(kw)
    return ScreenDef.model_validate(data)


def px(comp: Compositor, x: int, y: int) -> tuple[int, int, int]:
    return comp.canvas.img.getpixel((x, y))


# --- full render ------------------------------------------------------------


def test_render_fills_background_and_blits_full_frame() -> None:
    fb = FakeFrameBuffer()
    comp = Compositor(fb)
    comp.render(screen())
    assert px(comp, 0, 0) == BG and px(comp, 319, 239) == BG
    assert len(fb.full_blits) == 1
    assert len(fb.full_blits[0]) == 320 * 240 * 2
    assert fb.rect_blits == []


def test_render_paints_fills_in_z_order() -> None:
    fb = FakeFrameBuffer()
    comp = Compositor(fb)
    comp.render(
        screen(
            region(id="top", rect=[0, 0, 20, 20], z=10, fill=RED),
            region(id="under", rect=[0, 0, 40, 40], z=0, fill=BLUE),
        )
    )
    assert px(comp, 5, 5) == (255, 0, 0)  # higher z wins despite YAML order
    assert px(comp, 30, 30) == (0, 0, 255)
    assert px(comp, 100, 100) == BG


def test_z_ties_are_stable_yaml_order() -> None:
    fb = FakeFrameBuffer()
    comp = Compositor(fb)
    comp.render(
        screen(
            region(id="first", rect=[0, 0, 20, 20], z=1, fill=RED),
            region(id="second", rect=[0, 0, 20, 20], z=1, fill=GREEN),
        )
    )
    assert px(comp, 5, 5) == (0, 255, 0)  # later YAML entry paints last


def test_transparent_region_shows_background_through() -> None:
    fb = FakeFrameBuffer()
    comp = Compositor(fb)
    comp.render(
        screen(
            region(id="under", rect=[0, 0, 40, 40], z=0, fill=BLUE),
            region(id="ghost", rect=[0, 0, 320, 240], z=5, touch={"action": "noop"}),
        )
    )
    assert px(comp, 5, 5) == (0, 0, 255)  # transparent region didn't paint over
    assert px(comp, 100, 100) == BG


def test_prefs_override_named_colours() -> None:
    fb = FakeFrameBuffer()
    comp = Compositor(fb, prefs={"bg": "#010203", "accent": "#040506"})
    comp.render(screen(region(id="a", fill="accent")))
    assert px(comp, 100, 100) == (1, 2, 3)
    assert px(comp, 5, 5) == (4, 5, 6)


def test_unresolved_rect_raises() -> None:
    fb = FakeFrameBuffer()
    comp = Compositor(fb)
    s = screen(region(id="a", rect=None, anchor={"below": 0, "w": 10, "h": 10}))
    with pytest.raises(ValueError, match="unresolved"):
        comp.render(s)  # .resolve() was never called


# --- image regions ------------------------------------------------------------


def test_image_region_pastes_exact_size_asset(tmp_path: Path) -> None:
    Image.new("RGB", (30, 20), (9, 8, 7)).save(tmp_path / "tile.png")
    fb = FakeFrameBuffer()
    comp = Compositor(fb, assets_dir=tmp_path)
    comp.render(screen(region(id="a", rect=[10, 10, 30, 20], image="tile.png")))
    assert px(comp, 10, 10) == (9, 8, 7)
    assert px(comp, 39, 29) == (9, 8, 7)
    assert px(comp, 40, 30) == BG


def test_image_size_mismatch_raises(tmp_path: Path) -> None:
    Image.new("RGB", (30, 21), (9, 8, 7)).save(tmp_path / "tile.png")
    fb = FakeFrameBuffer()
    comp = Compositor(fb, assets_dir=tmp_path)
    s = screen(region(id="a", rect=[10, 10, 30, 20], image="tile.png"))
    with pytest.raises(ValueError, match="30x21"):
        comp.render(s)


# --- dirty-region updates ---------------------------------------------------


def test_render_region_blits_exactly_the_region_box() -> None:
    fb = FakeFrameBuffer()
    comp = Compositor(fb)
    s = screen(region(id="a", rect=[10, 20, 30, 40], fill=RED))
    comp.render(s)
    comp.render_region(s, "a")
    assert len(fb.rect_blits) == 1
    x, y, w, h, data = fb.rect_blits[0]
    assert (x, y, w, h) == (10, 20, 30, 40)
    assert len(data) == 30 * 40 * 2
    assert data == comp.canvas.to_rgb565((10, 20, 40, 60))


def test_render_region_repaints_overlaps_in_z_order() -> None:
    fb = FakeFrameBuffer()
    comp = Compositor(fb)
    s = screen(
        region(id="under", rect=[0, 0, 40, 40], z=0, fill=BLUE),
        region(id="over", rect=[20, 20, 40, 40], z=5, fill=RED),
    )
    comp.render(s)
    comp.render_region(s, "under")  # dirty box covers part of "over"
    assert px(comp, 5, 5) == (0, 0, 255)
    assert px(comp, 30, 30) == (255, 0, 0)  # overlap still shows the higher z
    x, y, w, h, data = fb.rect_blits[0]
    assert (x, y, w, h) == (0, 0, 40, 40)
    assert data == comp.canvas.to_rgb565((0, 0, 40, 40))


def test_render_region_repaints_background_around_transparent_region() -> None:
    fb = FakeFrameBuffer()
    comp = Compositor(fb)
    s = screen(region(id="ghost", rect=[50, 50, 20, 20], touch={"action": "noop"}))
    comp.render(s)
    comp.canvas.fill_rect(50, 50, 20, 20, (255, 255, 255))  # simulate stale pixels
    comp.render_region(s, "ghost")
    assert px(comp, 55, 55) == BG  # background restored, not white


def test_render_region_unknown_id_raises() -> None:
    fb = FakeFrameBuffer()
    comp = Compositor(fb)
    s = screen(region(id="a", fill=RED))
    comp.render(s)
    with pytest.raises(ValueError, match="ghost"):
        comp.render_region(s, "ghost")


# --- clipping -----------------------------------------------------------------


def test_out_of_bounds_region_is_clipped_not_crashing() -> None:
    fb = FakeFrameBuffer()
    comp = Compositor(fb)
    s = screen(region(id="edge", rect=[300, 220, 100, 100], fill=RED))
    comp.render(s)
    assert px(comp, 310, 230) == (255, 0, 0)
    comp.render_region(s, "edge")
    x, y, w, h, data = fb.rect_blits[0]
    assert (x, y, w, h) == (300, 220, 20, 20)  # clipped to the 320x240 canvas
    assert len(data) == 20 * 20 * 2


def test_fully_offscreen_region_render_region_is_a_noop() -> None:
    fb = FakeFrameBuffer()
    comp = Compositor(fb)
    s = screen(region(id="gone", rect=[400, 400, 10, 10], fill=RED))
    comp.render(s)
    comp.render_region(s, "gone")
    assert fb.rect_blits == []


def test_out_of_bounds_image_is_cropped_to_canvas(tmp_path: Path) -> None:
    img = Image.new("RGB", (40, 40), (1, 2, 3))
    img.paste((7, 7, 7), (0, 0, 1, 1))  # marker at asset origin
    img.save(tmp_path / "big.png")
    fb = FakeFrameBuffer()
    comp = Compositor(fb, assets_dir=tmp_path)
    s = screen(region(id="edge", rect=[-10, -10, 40, 40], image="big.png"))
    comp.render(s)
    # on-canvas part painted with the asset's visible portion, not its origin
    assert px(comp, 0, 0) == (1, 2, 3)
    assert px(comp, 29, 29) == (1, 2, 3)
    assert px(comp, 30, 30) == BG


# --- text regions (pixel probes — presence/placement, never glyph shapes) ----


def _off_color_pixels(
    comp: Compositor, box: tuple[int, int, int, int], color
) -> list[tuple[int, int]]:
    """(x, y) of pixels inside box (l, t, r, b) that are NOT the given colour."""
    left, top, right, bottom = box
    img = comp.canvas.img.crop(box)
    w = right - left
    return [(left + i % w, top + i // w) for i, p in enumerate(img.getdata()) if p != color]


def test_text_draws_over_fill_and_stays_inside_rect() -> None:
    comp = Compositor(FakeFrameBuffer())
    comp.render(
        screen(
            region(
                id="tile",
                rect=[10, 10, 100, 40],
                fill=RED,
                text={"value": "HELLO", "color": "#ffffff", "align": "center"},
            )
        )
    )
    assert _off_color_pixels(comp, (10, 10, 110, 50), (255, 0, 0))  # some glyph pixels
    assert px(comp, 5, 5) == BG  # nothing bleeds outside the rect
    assert _off_color_pixels(comp, (0, 60, 320, 240), BG) == []


def test_text_alone_renders_on_transparent_background() -> None:
    comp = Compositor(FakeFrameBuffer())
    comp.render(screen(region(id="label", rect=[0, 0, 120, 30], text={"value": "HI"})))
    assert _off_color_pixels(comp, (0, 0, 120, 30), BG)  # glyphs over the background
    assert _off_color_pixels(comp, (130, 0, 320, 240), BG) == []


def test_text_empty_value_paints_nothing() -> None:
    comp = Compositor(FakeFrameBuffer())
    comp.render(screen(region(id="tile", rect=[0, 0, 50, 20], fill=RED, text={"value": ""})))
    assert _off_color_pixels(comp, (0, 0, 50, 20), (255, 0, 0)) == []


def test_text_align_moves_glyphs() -> None:
    def centroid_x(align: str) -> float:
        comp = Compositor(FakeFrameBuffer())
        comp.render(
            screen(
                region(
                    id="tile",
                    rect=[0, 0, 300, 30],
                    fill=RED,
                    text={"value": "X", "align": align},
                )
            )
        )
        xs = [x for x, _ in _off_color_pixels(comp, (0, 0, 300, 30), (255, 0, 0))]
        assert xs
        return sum(xs) / len(xs)

    assert centroid_x("left") < centroid_x("center") < centroid_x("right")


def test_text_valign_moves_glyphs() -> None:
    def centroid_y(valign: str) -> float:
        comp = Compositor(FakeFrameBuffer())
        comp.render(
            screen(
                region(
                    id="tile",
                    rect=[0, 0, 60, 200],
                    fill=RED,
                    text={"value": "X", "valign": valign},
                )
            )
        )
        ys = [y for _, y in _off_color_pixels(comp, (0, 0, 60, 200), (255, 0, 0))]
        assert ys
        return sum(ys) / len(ys)

    assert centroid_y("top") < centroid_y("middle") < centroid_y("bottom")


def test_text_clipped_at_canvas_edge_does_not_crash_or_bleed() -> None:
    comp = Compositor(FakeFrameBuffer())
    comp.render(
        screen(
            region(
                id="edge",
                rect=[280, 220, 100, 60],  # hangs off right/bottom
                fill=RED,
                text={"value": "WWWWWWWW", "size": 30},
            )
        )
    )
    assert px(comp, 279, 219) == BG  # outside the region untouched


def test_render_region_repaints_text() -> None:
    fb = FakeFrameBuffer()
    comp = Compositor(fb)
    scr = screen(region(id="tile", rect=[10, 10, 100, 40], fill=RED, text={"value": "HELLO"}))
    comp.render(scr)
    comp.render_region(scr, "tile")
    assert len(fb.rect_blits) == 1
    assert _off_color_pixels(comp, (10, 10, 110, 50), (255, 0, 0))  # text survived the repaint
