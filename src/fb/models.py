# CyberDeck framebuffer HMI — screen/region config models

"""Pydantic models behind the YAML screen definitions.

A :class:`ScreenDef` is a pixel canvas with a background and a list of
:class:`RegionDef` rects painted in ``z`` order. Regions position themselves
either with an absolute ``rect: [x, y, w, h]`` or an ``anchor`` that
:meth:`ScreenDef.resolve` turns into a rect at load time.

Anchor semantics (``w``/``h`` required; ``x``/``y`` default to 0 when the axis
has no key):

- ``below: <id>``  — top edge on the sibling's bottom edge.
- ``below: <px>``  — top edge at that y.
- ``above: <id>``  — bottom edge on the sibling's top edge.
- ``above: <px>``  — bottom edge at that y.
- ``right: <id>``  — left edge on the sibling's right edge (to the right of it).
- ``right: <px>``  — right edge at that x.
- ``left: <id>``   — right edge on the sibling's left edge (to the left of it).
- ``left: <px>``   — left edge at that x.

So ``{below: statusbar, left: 0, w: 320, h: 200}`` sits flush under the status
bar at the left edge — the ``docs/fb-hmi.md`` example. Anchors may reference
anchored siblings in any order; cycles and unknown ids fail loudly.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, model_validator

_H_KEYS = ("left", "right")
_V_KEYS = ("above", "below")
_ANCHOR_KEYS = {*_H_KEYS, *_V_KEYS, "w", "h"}

Rect = tuple[int, int, int, int]  # (x, y, w, h)


class RegionDef(BaseModel):
    """One rect of content on a screen."""

    id: str
    rect: list[int] | None = None
    anchor: dict[str, int | str] | None = None
    z: int = 0
    fill: str | None = None
    image: str | None = None
    touch: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _check(self) -> RegionDef:
        if (self.rect is None) == (self.anchor is None):
            raise ValueError(f"region '{self.id}': exactly one of rect/anchor required")
        if self.rect is not None:
            if len(self.rect) != 4:
                raise ValueError(f"region '{self.id}': rect must be [x, y, w, h]")
            if self.rect[2] <= 0 or self.rect[3] <= 0:
                raise ValueError(f"region '{self.id}': rect w/h must be positive")
        if self.anchor is not None:
            unknown = set(self.anchor) - _ANCHOR_KEYS
            if unknown:
                raise ValueError(f"region '{self.id}': unknown anchor keys {sorted(unknown)}")
            for dim in ("w", "h"):
                if not isinstance(self.anchor.get(dim), int) or self.anchor[dim] <= 0:
                    raise ValueError(f"region '{self.id}': anchor needs positive int '{dim}'")
            for pair in (_H_KEYS, _V_KEYS):
                if all(k in self.anchor for k in pair):
                    raise ValueError(f"region '{self.id}': anchor has both {'/'.join(pair)}")
        if self.fill is not None and self.image is not None:
            raise ValueError(f"region '{self.id}': fill and image are mutually exclusive")
        if self.touch is not None and not isinstance(self.touch.get("action"), str):
            raise ValueError(f"region '{self.id}': touch requires an 'action' string")
        return self


class ScreenDef(BaseModel):
    """A full-screen page: background + regions painted in ``z`` order."""

    id: str
    size: list[int] = [320, 240]
    background: str = "black"
    regions: list[RegionDef] = []

    @model_validator(mode="after")
    def _check(self) -> ScreenDef:
        if len(self.size) != 2 or self.size[0] <= 0 or self.size[1] <= 0:
            raise ValueError(f"screen '{self.id}': size must be [w, h], positive")
        seen: set[str] = set()
        for region in self.regions:
            if region.id in seen:
                raise ValueError(f"screen '{self.id}': duplicate region id '{region.id}'")
            seen.add(region.id)
        return self

    def resolve(self) -> ScreenDef:
        """Turn every ``anchor`` into a ``rect`` (in place). Returns self.

        Multi-pass so anchors can reference siblings declared in any order;
        raises ``ValueError`` on unknown ids or cycles.
        """
        done: dict[str, Rect] = {
            r.id: (r.rect[0], r.rect[1], r.rect[2], r.rect[3])
            for r in self.regions
            if r.rect is not None
        }
        pending = [r for r in self.regions if r.rect is None]
        while pending:
            progressed = False
            for region in list(pending):
                rect = _resolve_anchor(region.anchor or {}, done)
                if rect is not None:
                    region.rect = list(rect)
                    done[region.id] = rect
                    pending.remove(region)
                    progressed = True
            if not progressed:
                stuck = ", ".join(r.id for r in pending)
                raise ValueError(
                    f"screen '{self.id}': unresolvable anchors (unknown or circular "
                    f"sibling refs): {stuck}"
                )
        return self


def _resolve_anchor(anchor: dict[str, int | str], done: dict[str, Rect]) -> Rect | None:
    """Rect for *anchor* given the already-resolved siblings, or None to retry."""
    w, h = int(anchor["w"]), int(anchor["h"])
    x = y = 0
    for key in (*_H_KEYS, *_V_KEYS):
        if key not in anchor:
            continue
        ref = anchor[key]
        if isinstance(ref, str):
            sib = done.get(ref)
            if sib is None:
                return None  # not resolved yet (or never will be — caller decides)
            sx, sy, sw, sh = sib
            if key == "left":
                x = sx - w
            elif key == "right":
                x = sx + sw
            elif key == "above":
                y = sy - h
            else:  # below
                y = sy + sh
        else:
            if key == "left":
                x = ref
            elif key == "right":
                x = ref - w
            elif key == "above":
                y = ref - h
            else:  # below
                y = ref
    return (x, y, w, h)
