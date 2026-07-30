# CyberDeckOS — data↔drawer contract for the tool/chrome glyphs

"""Every glyph a screen or a tool names must resolve to a real drawer.

The tool data (``toolkit/*.yaml``) and the icon engine (``src/fb/icons.py`` +
``src/fb/glyphs/``) are edited independently; a typo in an ``icon:`` field, or a
drawer renamed out from under the data, would otherwise surface as a blank tile
on the panel rather than a failed build. These tests are that CI tripwire.

The authored screen YAMLs (settings, netmodes, power, …) get their icons wired
in later commits; this file guards the toolkit data and the chrome/category
glyphs the plan calls for, plus the shared-glyph promise that a name reused
across categories is a single drawer.
"""

from __future__ import annotations

from src.fb import icons
from src.tooldata import load_categories

# Chrome/category glyphs the plan (docs/fb-icon-plan.md, Part C/D) requires as
# their own drawers, beyond the tool catalogue.
CHROME_GLYPHS = {
    "crosshair",
    "burst",
    "monitor",
    "sun",
    "palette",
    "shield",
    "keyboard",
    "moon",
    "plane",
    "speaker",
    "hotspot",
    "bridge",
    "stop",
    "reboot",
}


def test_every_toolkit_icon_resolves_to_a_drawer() -> None:
    registry = set(icons.icon_names())
    missing: list[str] = []
    for cat in load_categories():
        if cat.icon and cat.icon not in registry:
            missing.append(f"category {cat.id}: {cat.icon}")
        for tool in cat.tools:
            glyph = cat.icon_for(tool)
            if glyph and glyph not in registry:
                missing.append(f"{cat.id}/{tool.id}: {glyph}")
    assert not missing, missing


def test_chrome_and_category_glyphs_exist() -> None:
    registry = set(icons.icon_names())
    missing = sorted(CHROME_GLYPHS - registry)
    assert not missing, missing


def test_every_tool_icon_renders_non_blank() -> None:
    """A named drawer must actually paint something at panel sizes."""
    for cat in load_categories():
        for tool in cat.tools:
            glyph = cat.icon_for(tool)
            if not glyph:
                continue
            img = icons.render(glyph, "on", 24, color=cat.hue_for(tool))
            painted = sum(1 for px in img.getdata() if px[3] > 0)
            assert painted > 8, f"{cat.id}/{tool.id} glyph {glyph!r} rendered near-blank"


def test_authored_screen_icons_all_resolve() -> None:
    """Every `icon:` in a screens/*.yaml item names a real drawer."""
    from pathlib import Path

    from src.fb.loader import load_screen

    registry = set(icons.icon_names())
    missing: list[str] = []
    for path in sorted(Path("screens").glob("*.yaml")):
        screen = load_screen(path)
        for item in screen.items:
            if item.icon and item.icon not in registry:
                missing.append(f"{path.name}:{item.id} -> {item.icon}")
    assert not missing, missing


def test_shared_glyph_is_one_drawer_across_categories() -> None:
    """`spider-web` & friends: reused name, single drawer, tinted per use."""
    from src.fb.glyphs import DRAWERS

    # These are named by tools in more than one category per the catalogue.
    for shared in ("spider-web", "chain-links", "ping-echo", "split-panes", "folder"):
        assert shared in DRAWERS, f"expected shared glyph {shared!r} in the registry"
