# CyberDeckOS — Pentester Toolkit

"""The Explore menu's tool catalogue.

The tools themselves now live as data in ``toolkit/<category>.yaml`` — one file
per category, loaded and validated by :mod:`src.tooldata`. This module is the
thin compatibility layer the rest of the app still imports:

* :data:`TOOLKIT` — the historical ``(category_id, label, emoji, [(slug, label,
  (exec, interactive))])`` tuple tree, rebuilt from the YAML so anything that
  destructures it keeps working.
* :func:`build_explore` — the Explore submenu tree of :class:`MenuItem`, the same
  shape the Textual UI and the fb HMI have always consumed. It now also carries
  each tool's drawn ``icon`` / ``color`` (and the category's own tile icon), so
  the panel can render a distinct glyph per tool.

The run mode (capture vs interactive), the ``sudo`` prefix and the ``bash -c``
capture wrapper are all derived in :mod:`src.tooldata` — see :class:`ToolDef`.
The first token of a tool's ``exec`` is what ``tool_catalog`` checks for
"installed" and maps to a package.
"""

from __future__ import annotations

from .models import MenuItem
from .tooldata import ToolCategory, categories

# A spec is (exec_string, is_interactive) — the historical shape of a tool.
Spec = tuple[str, bool]


def _toolkit() -> list[tuple[str, str, str, list[tuple[str, str, Spec]]]]:
    return [
        (
            cat.id,
            cat.label,
            cat.emoji,
            [(t.id, t.label, t.spec) for t in cat.tools],
        )
        for cat in categories()
    ]


# The legacy tuple tree, rebuilt from the YAML category files.
TOOLKIT: list[tuple[str, str, str, list[tuple[str, str, Spec]]]] = _toolkit()


def _menu_item(cat: ToolCategory) -> MenuItem:
    items = [
        MenuItem(
            id=f"{cat.id}-{tool.id}",
            label=tool.label,
            icon=cat.icon_for(tool) or "",
            color=cat.hue_for(tool) or "",
            about=tool.about,
            type="command",
            exec=tool.spec[0],
            terminal=tool.terminal,
        )
        # `example` tools stay in the YAML as templates but never reach the menu
        # tree, so no tile is built for them anywhere (see docs: the deck hides
        # TUI tiles for programs it doesn't have installed).
        for tool in cat.tools
        if not tool.example
    ]
    return MenuItem(
        id=cat.id,
        label=cat.label,
        icon=cat.icon or cat.emoji,
        color=cat.hue or "",
        type="submenu",
        items=items,
    )


def build_explore() -> list[MenuItem]:
    """Turn the toolkit category files into the Explore submenu tree."""
    return [_menu_item(cat) for cat in categories()]
