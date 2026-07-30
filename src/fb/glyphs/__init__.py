# CyberDeck framebuffer HMI — the drawn tool/chrome glyph set

"""The procedural icon glyphs, split into reviewable per-family modules.

Each submodule exports a ``DRAWERS`` mapping of ``glyph-name -> drawer`` (see
:mod:`src.fb.glyphs._util` for the drawer contract). :data:`DRAWERS` here merges
them into one registry that :mod:`src.fb.icons` folds in beside its own chrome
drawers, so a screen can name any of ~150 tool glyphs the same way it names the
built-in ``wifi``/``gear``/``clock``.

A glyph name may legitimately be shared by tools in different categories (e.g.
``spider-web`` for recon-ng and wapiti) — it is drawn once, in its owning
module, and tinted per use. Two *different* drawers claiming the same name is a
bug, so the merge fails loudly on a collision rather than letting one silently
win.
"""

from __future__ import annotations

from src.fb.glyphs import chrome, desktop, machine, netscan, offense, wireless
from src.fb.glyphs._util import Drawer

_MODULES = (netscan, offense, wireless, machine, desktop, chrome)


def _merge() -> dict[str, Drawer]:
    merged: dict[str, Drawer] = {}
    for module in _MODULES:
        for name, drawer in module.DRAWERS.items():
            if name in merged and merged[name] is not drawer:
                raise ValueError(
                    f"glyph '{name}' is defined by two modules "
                    f"({module.__name__} and an earlier one)"
                )
            merged[name] = drawer
    return merged


DRAWERS: dict[str, Drawer] = _merge()
