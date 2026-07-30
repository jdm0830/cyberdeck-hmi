# CyberDeck framebuffer HMI — grid pagination

"""Expand a ``grid`` region + the screen's ``items`` into per-page tile regions.

The compositor, hit-test and focus logic all operate on
:class:`~src.fb.models.ScreenDef.regions`. Rather than teach them about dynamic
lists, :func:`expand` produces a fresh ScreenDef for a given page where the grid
region is replaced by concrete tile regions (fill + centred label + touch
action) laid out columns x rows inside the grid's rect. Everything downstream
stays oblivious to pagination.

The bottom bar is authored as ordinary regions in the YAML. Two conveniences
tie it to the page state:

- any ``{page}`` / ``{pages}`` placeholder in a text region's ``value`` is
  substituted with the 1-based current page and the total page count;
- ``page:next`` / ``page:prev`` touch actions are handled by the runtime, which
  clamps the page and re-expands.

:func:`page_count` reports how many pages the screen's items need at the grid's
capacity, so the runtime can clamp navigation without rebuilding tiles.
"""

from __future__ import annotations

from src.fb import layout
from src.fb.models import ItemDef, RegionDef, ScreenDef

_TILE_Z = 5  # tiles sit above a grid backdrop but below chrome (statusbar z=10)


def _grid_region(screen: ScreenDef) -> RegionDef | None:
    return next((r for r in screen.regions if r.grid is not None), None)


def capacity(screen: ScreenDef) -> int:
    """Tiles per page for this screen's grid (0 if it has none)."""
    grid = _grid_region(screen)
    if grid is None:
        return 0
    return int(grid.grid["columns"]) * int(grid.grid["rows"])  # type: ignore[index]


def page_count(screen: ScreenDef) -> int:
    """Number of pages needed to show every item (>=1)."""
    per = capacity(screen)
    if per == 0 or not screen.items:
        return 1
    return (len(screen.items) + per - 1) // per


def expand(screen: ScreenDef, page: int) -> ScreenDef:
    """A copy of *screen* with the grid replaced by *page*'s tile regions.

    Text placeholders ``{page}``/``{pages}`` are filled in. The returned screen
    is fully resolved (all rects concrete) and safe to render/hit-test.
    """
    out = screen.model_copy(deep=True)
    pages = page_count(screen)
    page = max(0, min(page, pages - 1))
    grid = _grid_region(out)
    if grid is not None:
        tiles = _tiles(grid, screen.items, page)
        out.regions = [r for r in out.regions if r.grid is None] + tiles
    for region in out.regions:
        if region.text is not None and isinstance(region.text.get("value"), str):
            region.text["value"] = (
                region.text["value"].replace("{page}", str(page + 1)).replace("{pages}", str(pages))
            )
    return out


def _tiles(grid: RegionDef, items: list[ItemDef], page: int) -> list[RegionDef]:
    spec = grid.grid or {}
    cols, rows = int(spec["columns"]), int(spec["rows"])
    gap = int(spec.get("gap", layout.GAP))
    gx, gy, gw, gh = grid.rect  # type: ignore[misc]  # resolved before expand()
    tile_w = (gw - gap * (cols - 1)) // cols
    tile_h = (gh - gap * (rows - 1)) // rows
    tile_fill = spec.get("tile_fill", "surface")
    tile_color = spec.get("tile_color", "text")
    text_size = int(spec.get("text_size", 13))

    per = cols * rows
    start = page * per
    page_items = items[start : start + per]
    out: list[RegionDef] = []
    for slot, item in enumerate(page_items):
        row, col = divmod(slot, cols)
        x = gx + col * (tile_w + gap)
        y = gy + row * (tile_h + gap)
        label = f"{item.label}  {item.badge}" if item.badge else item.label
        color = item.color or tile_color
        # The fill tile carries the touch; label + optional icon overlay on top.
        out.append(
            RegionDef(
                id=f"tile-{item.id}",
                rect=[x, y, tile_w, tile_h],
                z=_TILE_Z,
                fill=item.fill or tile_fill,
                touch={"action": item.action},
            )
        )
        if item.icon:
            # icon on the left, label left-aligned in the remaining width
            isize = min(tile_h - 8, 28)
            pad = 8
            # The icon carries its own hue (playful colour), independent of the
            # label: `icon_color` tints just the glyph; a bare `color` (no
            # `icon_color`) tints both, so the old single-colour tiles are
            # unchanged.
            icon_spec = {"name": item.icon}
            icon_hue = item.icon_color or item.color
            if icon_hue:
                icon_spec["color"] = icon_hue
            out.append(
                RegionDef(
                    id=f"tile-{item.id}-icon",
                    rect=[x + pad, y + (tile_h - isize) // 2, isize, isize],
                    z=_TILE_Z + 1,
                    icon=icon_spec,
                )
            )
            text_x = x + pad + isize + 6
            out.append(
                RegionDef(
                    id=f"tile-{item.id}-label",
                    rect=[text_x, y, x + tile_w - text_x, tile_h],
                    z=_TILE_Z + 1,
                    text={"value": label, "color": color, "size": text_size, "align": "left"},
                )
            )
        else:
            out.append(
                RegionDef(
                    id=f"tile-{item.id}-label",
                    rect=[x, y, tile_w, tile_h],
                    z=_TILE_Z + 1,
                    text={"value": label, "color": color, "size": text_size, "align": "center"},
                )
            )
    return out
