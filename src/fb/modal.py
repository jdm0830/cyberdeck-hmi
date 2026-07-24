# CyberDeck framebuffer HMI — modal dialog widget

"""A centered confirm/alert panel drawn *over* the current screen.

Unlike a screen, a modal doesn't replace what's behind it — the runtime keeps
the underlying frame and paints this panel on top (see
``Compositor.render_overlay`` / ``Runtime.open_modal``). The widget itself is
pure: :func:`build_modal` turns a :class:`Modal` spec into region dicts (in the
loader's shape) for a bordered panel with a title, a message, and one or two
buttons whose taps fire ``modal:confirm`` / ``modal:cancel``.

Two shapes:

- **confirm** (``cancel_label`` set) — Cancel (muted) + Confirm (accent).
- **alert** (``cancel_label=None``) — a single full-width Confirm button.

Geometry is centered on the panel via :mod:`src.fb.layout` tokens, so it tracks
the screen size like everything else.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.fb import layout

MODAL_W = 280
MODAL_H = 150
_BORDER = 2
_PAD = 12
_BTN_H = 40
_BTN_GAP = 8


@dataclass
class Modal:
    """A modal spec: what to say and how the buttons read."""

    title: str
    message: str
    confirm_label: str = "Confirm"
    cancel_label: str | None = "Cancel"  # None -> single-button alert

    @property
    def is_alert(self) -> bool:
        return self.cancel_label is None


def modal_box() -> tuple[int, int, int, int]:
    """The (left, top, right, bottom) bounding box the overlay must blit."""
    x = (layout.PANEL_W - MODAL_W) // 2
    y = (layout.PANEL_H - MODAL_H) // 2
    return (x - _BORDER, y - _BORDER, x + MODAL_W + _BORDER, y + MODAL_H + _BORDER)


def build_modal(modal: Modal) -> dict[str, Any]:
    """Region dicts for *modal* — a bordered panel with title/message/buttons."""
    x = (layout.PANEL_W - MODAL_W) // 2
    y = (layout.PANEL_H - MODAL_H) // 2
    inner_w = MODAL_W - 2 * _PAD
    btn_y = y + MODAL_H - _PAD - _BTN_H

    regions: list[dict[str, Any]] = [
        # 2px accent frame behind the panel for separation from the screen.
        {
            "id": "modal-border",
            "rect": [x - _BORDER, y - _BORDER, MODAL_W + 2 * _BORDER, MODAL_H + 2 * _BORDER],
            "z": 100,
            "fill": "accent",
        },
        {"id": "modal-panel", "rect": [x, y, MODAL_W, MODAL_H], "z": 101, "fill": "surface"},
        {
            "id": "modal-title",
            "rect": [x + _PAD, y + _PAD, inner_w, 22],
            "z": 102,
            "text": {"value": modal.title, "color": "accent", "size": 16, "align": "left"},
        },
        {
            "id": "modal-message",
            "rect": [x + _PAD, y + _PAD + 30, inner_w, 44],
            "z": 102,
            "text": {"value": modal.message, "color": "text", "size": 13, "align": "left"},
        },
    ]

    if modal.is_alert:
        regions.append(
            {
                "id": "modal-confirm",
                "rect": [x + _PAD, btn_y, inner_w, _BTN_H],
                "z": 102,
                "fill": "accent",
                "text": {
                    "value": modal.confirm_label,
                    "color": "bg",
                    "size": 15,
                    "align": "center",
                },
                "touch": {"action": "modal:confirm"},
            }
        )
    else:
        half = (inner_w - _BTN_GAP) // 2
        regions.append(
            {
                "id": "modal-cancel",
                "rect": [x + _PAD, btn_y, half, _BTN_H],
                "z": 102,
                "fill": "muted",
                "text": {"value": modal.cancel_label, "color": "bg", "size": 15, "align": "center"},
                "touch": {"action": "modal:cancel"},
            }
        )
        regions.append(
            {
                "id": "modal-confirm",
                "rect": [x + _PAD + half + _BTN_GAP, btn_y, inner_w - half - _BTN_GAP, _BTN_H],
                "z": 102,
                "fill": "accent",
                "text": {
                    "value": modal.confirm_label,
                    "color": "bg",
                    "size": 15,
                    "align": "center",
                },
                "touch": {"action": "modal:confirm"},
            }
        )

    return {"id": "modal", "background": "bg", "regions": regions}
