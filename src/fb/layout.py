# CyberDeck framebuffer HMI — layout tokens + shared chrome

"""The single source of truth for HMI geometry.

Every pixel dimension the screens use lives here as a named token. Screen YAML
references tokens by name (``rect: [BODY_X, BODY_Y, BODY_W, BODY_H]``) instead
of magic numbers, and the standard chrome (status bar, title, bottom bar, Back,
pager) is built once by :func:`chrome`. Change a base token — say
:data:`STATUSBAR_H` — and every derived rect and every screen recomputes; no
hand-editing of dependent numbers anywhere.

Two consumers:

- :mod:`src.fb.loader` calls :func:`resolve_tokens` to swap token names for
  ints in a raw screen dict, and :func:`chrome` to inject the shared bands when
  a screen declares ``chrome: {kind: ...}``.
- Tests import the tokens directly to assert derived geometry.

The layering rule: **base tokens** are chosen; **derived tokens** are computed
from them; nothing downstream re-derives. Adjusting the look means editing a
base token (or a screen's own token-referenced rect), never a formula spread
across files.
"""

from __future__ import annotations

from typing import Any

# --- base tokens (the knobs you actually turn) ------------------------------
PANEL_W = 320
PANEL_H = 240
MARGIN = 4  # inset from the panel edge for body content
GAP = 4  # gap between tiles and between bottom-bar buttons
STATUSBAR_H = 18
TITLE_H = 20
BOTTOMBAR_H = 28
BAR_PAD = 2  # inset of buttons within the bottom bar
BACK_W = 74
NAV_W = 40  # prev / next button width
IND_W = 84  # page-indicator width
GRID_COLS = 2  # default paginated-grid shape
GRID_ROWS = 3

# --- derived tokens (never hand-edit; recomputed from the base) -------------
CONTENT_W = PANEL_W - 2 * MARGIN  # usable width inside the side margins
TITLE_Y = STATUSBAR_H  # title band sits directly under the status bar
BODY_X = MARGIN
BODY_Y = TITLE_Y + TITLE_H  # content/grid area starts below the title
BOTTOMBAR_Y = PANEL_H - BOTTOMBAR_H
BODY_W = CONTENT_W
BODY_H = BOTTOMBAR_Y - BODY_Y  # content height between title and bottom bar

# root screens (menu) have no title/bottom bar — body runs statusbar → floor
ROOT_BODY_Y = STATUSBAR_H + GAP
ROOT_BODY_H = PANEL_H - ROOT_BODY_Y - GAP

# bottom-bar button band
BTN_Y = BOTTOMBAR_Y + BAR_PAD
BTN_H = BOTTOMBAR_H - 2 * BAR_PAD
BACK_X = MARGIN
NEXT_X = PANEL_W - MARGIN - NAV_W
PREV_X = NEXT_X - GAP - NAV_W
IND_X = (PANEL_W - IND_W) // 2

# status bar: a tappable network icon on the left, battery+clock text on the right
SB_STAT_W = 132
SB_ICON_W = STATUSBAR_H + 8  # a comfortable tap target around the icon
SB_NET_W = PANEL_W - 2 * MARGIN - SB_STAT_W  # (retained for reference)

# z bands: content low, tiles mid, bottom bar above content, statusbar top
Z_CONTENT = 0
Z_BOTTOMBAR = 8
Z_BAR_ITEM = 9
Z_STATUSBAR = 10

# The token table the loader substitutes into screen YAML. Every UPPER_SNAKE int
# above is exported by name; a screen writes the name, the loader writes the int.
TOKENS: dict[str, int] = {
    name: value
    for name, value in list(globals().items())
    if name.isupper() and isinstance(value, int)
}


def resolve_tokens(data: dict[str, Any]) -> dict[str, Any]:
    """Swap token names for ints in a raw screen dict (in place) and return it.

    Substitution is targeted so it can never touch a colour name or a label:

    - ``size`` (screen) and every region ``rect`` — each element must be an int
      or a known token; a stray string is a config error (raised loudly).
    - ``anchor`` / ``grid`` values — a string is replaced only if it names a
      token; otherwise it is left alone (sibling ids, colour names, aligns).
    """
    if "size" in data:
        data["size"] = [_strict(v, "size") for v in data["size"]]
    for region in data.get("regions", []):
        if "rect" in region and region["rect"] is not None:
            region["rect"] = [
                _strict(v, f"region '{region.get('id')}' rect") for v in region["rect"]
            ]
        for key in ("anchor", "grid"):
            block = region.get(key)
            if isinstance(block, dict):
                region[key] = {k: _lenient(v) for k, v in block.items()}
    return data


def _strict(value: Any, where: str) -> int:
    """Numeric slot: int passes through, token name resolves, else error."""
    if isinstance(value, bool):
        raise ValueError(f"{where}: expected a number or token, got bool")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value in TOKENS:
        return TOKENS[value]
    raise ValueError(f"{where}: '{value}' is not a number or a known layout token")


def _lenient(value: Any) -> Any:
    """anchor/grid slot: resolve token names; leave everything else untouched."""
    if isinstance(value, str) and value in TOKENS:
        return TOKENS[value]
    return value


# --- shared chrome ----------------------------------------------------------

_CHROME_KINDS = ("root", "standard", "nav")


def _sb_icon(
    rid: str,
    name: str,
    x: int,
    *,
    state: str | None = None,
    action: str | None = None,
    frames: int | None = None,
) -> dict[str, Any]:
    # no explicit colour: each icon uses its per-name hue (network uses state)
    icon: dict[str, Any] = {"name": name, "size": STATUSBAR_H - 4}
    if state is not None:
        icon["state"] = state
    if frames is not None:
        icon["frames"] = frames
    region: dict[str, Any] = {
        "id": rid,
        "rect": [x, 0, STATUSBAR_H, STATUSBAR_H],
        "z": Z_STATUSBAR + 1,
        "icon": icon,
    }
    if action is not None:
        region["touch"] = {"action": action}
    return region


def _sb_text(rid: str, value: str, x: int, w: int, align: str, refresh: float) -> dict[str, Any]:
    return {
        "id": rid,
        "rect": [x, 0, w, STATUSBAR_H],
        "z": Z_STATUSBAR + 1,
        "text": {"value": value, "color": "text", "size": 12, "align": align},
        "refresh": refresh,
    }


def build_statusbar(values: dict[str, str]) -> list[dict[str, Any]]:
    """The status strip for the current *values* — only relevant segments, packed.

    Network + clock are always shown. Battery appears only when a charge is
    sensed, clipboard/jobs only when their count is non-empty — so an
    unbatteried deck shows no battery icon, and an empty clipboard none. The
    left cluster packs from the left, the right cluster from the right, so
    hidden segments leave no gap. Text stays a live binding; the runtime
    resolves + refreshes it.
    """
    ic = STATUSBAR_H
    segs: list[dict[str, Any]] = [
        _sb_icon("sb-net", "wifi", MARGIN, state="{netstate}", action="screen:network", frames=3),
    ]
    lx = MARGIN + ic + 2  # left cursor after the network icon
    if values.get("bt"):  # a connected Bluetooth device — tap to open the BT page
        segs.append(_sb_icon("sb-bt", "bluetooth", lx, action="screen:bluetooth"))
        lx += ic + 2
    if values.get("batt"):
        segs.append(_sb_icon("sb-bat-icon", "battery", lx))
        segs.append(_sb_text("sb-bat", "{batt}", lx + ic + 2, 40, "left", 10))

    # right cluster: clock (always), then jobs, then clipboard — packed leftward
    rx = PANEL_W - MARGIN

    def put_text(rid: str, value: str, w: int, refresh: float, align: str = "left") -> None:
        nonlocal rx
        rx -= w
        segs.append(_sb_text(rid, value, rx, w, align, refresh))

    def put_icon(rid: str, name: str, action: str | None = None) -> None:
        nonlocal rx
        rx -= ic
        segs.append(_sb_icon(rid, name, rx, action=action))

    put_text("sb-clock", "{clock}", 40, 2, "right")  # the time reads fine on its own
    if values.get("jobs"):
        rx -= 3
        put_text("sb-jobs", "{jobs}", 16, 3)
        put_icon("sb-jobs-icon", "jobs")
    if values.get("clipcount"):
        rx -= 3
        put_text("sb-clip", "{clipcount}", 14, 3)
        put_icon("sb-clip-icon", "clipboard", action="screen:clipboard")
    return segs


def chrome(kind: str, title: str = "", accent: str = "text") -> list[dict[str, Any]]:
    """The standard chrome regions for a screen *kind*, built from the tokens.

    - ``root`` — status bar only (the home menu; no Back at the top level).
    - ``standard`` — status bar + title band + bottom bar with a Back button.
    - ``nav`` — ``standard`` plus a centred ``{page} / {pages}`` indicator and
      prev/next buttons (for paginated grids).

    Returned as raw region dicts so the loader can merge them with the screen's
    own regions before validation.
    """
    if kind not in _CHROME_KINDS:
        raise ValueError(f"unknown chrome kind '{kind}' (expected {_CHROME_KINDS})")
    # Just the bar fill here; the runtime injects the live segments (only the
    # relevant ones) via build_statusbar once it can read the providers.
    regions: list[dict[str, Any]] = [
        {
            "id": "statusbar",
            "rect": [0, 0, PANEL_W, STATUSBAR_H],
            "z": Z_STATUSBAR,
            "fill": "surface",
        },
    ]
    if kind == "root":
        return regions
    regions.append(
        {
            "id": "title",
            "rect": [MARGIN, TITLE_Y, CONTENT_W, TITLE_H],
            "z": 1,
            "text": {"value": title, "color": accent, "size": 14},
        }
    )
    regions.append(
        {
            "id": "bottombar",
            "rect": [0, BOTTOMBAR_Y, PANEL_W, BOTTOMBAR_H],
            "z": Z_BOTTOMBAR,
            "fill": "black",
        }
    )
    regions.append(
        {
            "id": "btn-back",
            "rect": [BACK_X, BTN_Y, BACK_W, BTN_H],
            "z": Z_BAR_ITEM,
            "fill": "muted",
            "text": {"value": "< BACK", "color": "bg", "size": 12, "align": "center"},
            "touch": {"action": "back"},
        }
    )
    if kind == "nav":
        regions.append(
            {
                "id": "page-ind",
                "rect": [IND_X, BTN_Y, IND_W, BTN_H],
                "z": Z_BAR_ITEM,
                "text": {
                    "value": "{page} / {pages}",
                    "color": "muted",
                    "size": 12,
                    "align": "center",
                },
            }
        )
        regions.append(
            {
                "id": "btn-prev",
                "rect": [PREV_X, BTN_Y, NAV_W, BTN_H],
                "z": Z_BAR_ITEM,
                "fill": "surface",
                "text": {"value": "<", "color": "text", "size": 18, "align": "center"},
                "touch": {"action": "page:prev"},
            }
        )
        regions.append(
            {
                "id": "btn-next",
                "rect": [NEXT_X, BTN_Y, NAV_W, BTN_H],
                "z": Z_BAR_ITEM,
                "fill": "surface",
                "text": {"value": ">", "color": "text", "size": 18, "align": "center"},
                "touch": {"action": "page:next"},
            }
        )
    return regions


def apply(data: dict[str, Any]) -> dict[str, Any]:
    """Expand a screen's ``chrome`` declaration, then resolve tokens.

    ``chrome`` may be a kind string (``chrome: standard``) or a mapping
    (``chrome: {kind: nav, title: EXPLORE, accent: accent}``). The built chrome
    regions are prepended so a screen's own regions can anchor against them.
    """
    spec = data.pop("chrome", None)
    if spec is not None:
        if isinstance(spec, str):
            spec = {"kind": spec}
        if not isinstance(spec, dict) or "kind" not in spec:
            raise ValueError("chrome must be a kind string or a mapping with a 'kind'")
        built = chrome(spec["kind"], spec.get("title", ""), spec.get("accent", "text"))
        data["regions"] = built + list(data.get("regions", []))
    return resolve_tokens(data)
