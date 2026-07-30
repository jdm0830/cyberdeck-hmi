# CyberDeck framebuffer HMI — dynamic Explore category screens

"""Build paginated tool-list screens from the toolkit data, on demand.

The Explore grid lists tool *categories*; tapping one fires ``cat:<id>``. The
category's tools aren't hand-authored YAML — they come from
:func:`src.toolkit.build_explore` (the same source the Textual UI uses). This
module turns one category into a screen *dict* in exactly the shape the loader
expects (``chrome`` + a paginated ``grid`` + ``items``), so the runtime can show
it through the normal expand/render path with zero special cases.

Tapping a tool tile fires ``tool:<cat>:<id>``, which :func:`tool_screen` turns
into a detail screen (command + install status + EDIT & RUN). That button emits
``run:<cat>:<tool>``; the runtime opens :mod:`src.fb.editline` on the command
from :func:`tool_command` and spawns whatever the user leaves in the field, so
the entry here is a starting point rather than the final word.
"""

from __future__ import annotations

from typing import Any


def _categories() -> dict[str, Any]:
    from src.toolkit import build_explore

    return {cat.id: cat for cat in build_explore()}


def category_ids() -> list[str]:
    """Every Explore category id, in toolkit order (for the Explore grid)."""
    return list(_categories())


def _tool_present(exec_: str) -> bool:
    """Is this tool runnable here, allowing for distro binary renames?

    ``is_command_available`` checks the literal name in the exec string. Debian
    renames some binaries on install (bat -> batcat), so the literal check calls
    an installed tool missing — which badges it "·get" and offers a package that
    is already present.
    """
    from src.services.tool_catalog import resolve_binary
    from src.utils.paths import extract_executable, is_command_available

    if is_command_available(exec_):
        return True
    binary = (extract_executable(exec_) or "").split("/")[-1]
    return bool(binary) and resolve_binary(binary) is not None


def category_screen(cat_id: str) -> dict[str, Any]:
    """A screen dict for *cat_id*'s tools — nav chrome + a paginated grid.

    Unknown ids yield a titled empty screen rather than raising, so a stale
    action degrades to a back-able placeholder instead of crashing the loop.
    """
    cat = _categories().get(cat_id)
    if cat is None:
        return {
            "id": f"cat-{cat_id}",
            "background": "bg",
            "chrome": {"kind": "standard", "title": cat_id.upper(), "accent": "accent"},
            "regions": [
                {
                    "id": "content",
                    "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"],
                    "fill": "surface",
                }
            ],
        }
    # Badge tools that are not on PATH with "·get", the same marker the Textual
    # MenuGrid used — a missing tool stays tappable (drilling in offers the
    # install), it just says so up front instead of failing in the PTY.
    items = []
    for tool in cat.items or []:
        label = str(tool.label)
        if not _tool_present(getattr(tool, "exec", "") or ""):
            label = f"{label} ·get"
        item = {"id": tool.id, "label": label, "action": f"tool:{cat_id}:{tool.id}"}
        if tool.icon:
            item["icon"] = tool.icon
            if tool.color:
                item["icon_color"] = tool.color
        items.append(item)
    return {
        "id": f"cat-{cat_id}",
        "background": "bg",
        "chrome": {"kind": "nav", "title": str(cat.label).upper(), "accent": "accent"},
        "regions": [
            {
                "id": "grid",
                "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"],
                "grid": {
                    "columns": 2,
                    "rows": 3,
                    "gap": "GAP",
                    "tile_fill": "surface",
                    "tile_color": "text",
                    "text_size": 12,
                },
            }
        ],
        "items": items,
    }


def _find_tool(cat_id: str, tool_id: str) -> Any | None:
    cat = _categories().get(cat_id)
    if cat is None:
        return None
    return next((t for t in (cat.items or []) if t.id == tool_id), None)


def _clean_command(exec_: str) -> str:
    """Unwrap a ``bash -c "…"`` capture command to the bare command line."""
    text = (exec_ or "").strip()
    if text.startswith("bash -c "):
        inner = text[len("bash -c ") :].strip()
        if len(inner) >= 2 and inner[0] in "\"'" and inner[-1] == inner[0]:
            return inner[1:-1]
    return text


def tool_command(cat_id: str, tool_id: str) -> tuple[str, str] | None:
    """The ``(command, label)`` to run for a tool, or ``None`` if unknown.

    The command is the tool's ``exec`` unwrapped from any ``bash -c "…"``
    capture wrapper — the terminal runs it through its own shell. Used by the
    runtime to spawn the tool in the PTY-backed terminal (``run:<cat>:<tool>``).
    """
    tool = _find_tool(cat_id, tool_id)
    if tool is None:
        return None
    command = _clean_command(getattr(tool, "exec", "") or "")
    label = str(getattr(tool, "label", tool_id))
    return command, label


def tool_screen(cat_id: str, tool_id: str) -> dict[str, Any]:
    """A tool-detail screen: the command it runs, whether it's installed, RUN.

    The deepest drill level (menu → explore → category → tool). The button fires
    ``run:<cat>:<tool>``, which the runtime turns into an editable command line
    and then a PTY. Command text and install status come live from the toolkit
    and PATH.
    """
    from src.fb import layout

    tool = _find_tool(cat_id, tool_id)
    if tool is None:
        return {
            "id": f"tool-{tool_id}",
            "background": "bg",
            "chrome": {"kind": "standard", "title": tool_id.upper(), "accent": "accent"},
            "regions": [
                {
                    "id": "content",
                    "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"],
                    "fill": "surface",
                }
            ],
        }

    from src.services.tool_catalog import install_for
    from src.utils.paths import extract_executable

    raw_exec = getattr(tool, "exec", "") or ""
    command = _clean_command(raw_exec)
    installed = _tool_present(raw_exec)
    binary = (extract_executable(raw_exec) or "").split("/")[-1]
    install = install_for(binary) if binary else None
    manual = install is not None and install.kind == "manual"

    if installed:
        status, status_color = "Installed ✓", "accent"
    elif manual:
        status, status_color = install.spec, "muted"  # the reason, not an offer
    else:
        via = f" (via {install.kind})" if install is not None else ""
        status, status_color = f"Not installed{via}", "accent2"

    # The primary button is whatever the tool actually needs next: a missing tool
    # cannot be run, so offering EDIT & RUN would just fail in the PTY. A manual
    # tool gets no action at all — the status line already says why.
    if installed or manual:
        btn_label = "EDIT & RUN" if installed else "UNAVAILABLE"
        btn_action = f"run:{cat_id}:{tool_id}" if installed else "back"
        btn_fill = "accent" if installed else "surface2"
    else:
        btn_label = f"INSTALL {install.spec.split('/')[-1]}" if install else "INSTALL"
        btn_action = f"get:{cat_id}:{tool_id}"
        btn_fill = "accent2"
    x, w = layout.BODY_X + 6, layout.BODY_W - 12
    run_h = 46
    icon_sz = 40
    # A header band carries the tool's own glyph and its one-line blurb; the
    # command/status block sits below it. Both header pieces are optional — a
    # tool with no icon or no `about` just leaves that slot empty.
    head_y = layout.BODY_Y + 8
    text_x = x + (icon_sz + 8 if tool.icon else 0)
    regions: list[dict[str, Any]] = [
        {
            "id": "content",
            "rect": [layout.BODY_X, layout.BODY_Y, layout.BODY_W, layout.BODY_H],
            "fill": "surface",
        }
    ]
    if tool.icon:
        icon_spec: dict[str, Any] = {"name": tool.icon, "size": icon_sz}
        if tool.color:
            icon_spec["color"] = tool.color
        regions.append(
            {
                "id": "tool-icon",
                "rect": [x, head_y, icon_sz, icon_sz],
                "z": 1,
                "icon": icon_spec,
            }
        )
    if tool.about:
        regions.append(
            {
                "id": "about",
                "rect": [text_x, head_y, x + w - text_x, icon_sz],
                "z": 1,
                "text": {"value": tool.about, "color": "text", "size": 11, "align": "left"},
            }
        )
    body_y = head_y + icon_sz + 8
    regions += [
        {
            "id": "cmd-label",
            "rect": [x, body_y, w, 12],
            "z": 1,
            "text": {"value": "COMMAND", "color": "muted", "size": 9, "align": "left"},
        },
        {
            "id": "cmd",
            "rect": [x, body_y + 14, w, 20],
            "z": 1,
            "text": {
                "value": command or "(none)",
                "color": "text",
                "size": 12,
                "align": "left",
            },
        },
        {
            "id": "status",
            "rect": [x, body_y + 40, w, 16],
            "z": 1,
            "text": {"value": status, "color": status_color, "size": 12, "align": "left"},
        },
        {
            "id": "btn-run",
            "rect": [x, layout.BOTTOMBAR_Y - run_h - 6, w, run_h],
            "z": 2,
            "fill": btn_fill,
            # Not plain "RUN": for an installed tool the button opens the
            # line editor on this command first, and the label says so
            # before the tap. For a missing one it installs instead.
            "text": {
                "value": btn_label,
                "color": "bg" if btn_fill != "surface2" else "muted",
                "size": 16 if len(btn_label) > 11 else 18,
                "align": "center",
            },
            "touch": {"action": btn_action},
        },
    ]
    return {
        "id": f"tool-{tool_id}",
        "background": "bg",
        "chrome": {"kind": "standard", "title": str(tool.label), "accent": "accent"},
        "regions": regions,
    }
