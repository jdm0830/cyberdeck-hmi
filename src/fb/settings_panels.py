# CyberDeck framebuffer HMI — Settings sub-screens

"""The pages behind the Settings grid, built from live state on every visit.

Same contract as :mod:`src.fb.panels`: a builder returns a screen *dict* in the
loader's shape and the runtime shows it through the normal pipeline. Opening a
page is an ordinary ``screen:<name>`` action (so Back/history work unchanged);
**changing** a setting is ``set:<page>:<op>[:<arg>]``, which :func:`set_action`
performs before returning the rebuilt page for an in-place repaint.

Everything is edited through the existing service layer, so the Textual UI and
the HMI can never disagree about what a setting means:

===============  ==================================================
page             store / service
===============  ==================================================
``sysinfo``      :mod:`src.services.system_stats` (read-only)
``display``      :mod:`src.services.backlight`
``clock``        ``prefs.json`` — :class:`~src.services.prefs.ClockConfig`
``theme``        ``theme.json`` + ``fb-colors.json`` (applied live)
``vpn``          :mod:`src.services.vpn` (tailscale, via the terminal)
``jobs``         :data:`src.services.jobs.registry`
``screensaver``  ``prefs.json`` — ``ScreensaverConfig`` + ``BootSplashConfig``
``input``        ``input-map.json`` — the daemon hot-reloads on save
===============  ==================================================

Two interactions the runtime owns rather than this module: ops that need a real
terminal (tailscale auth) come back from :func:`set_command` as a shell command,
and a ``theme:`` op means the runtime must re-read ``fb-colors.json`` before it
repaints.
"""

from __future__ import annotations

import contextlib
import os
from typing import Any

from src.fb import layout

# --- row geometry -----------------------------------------------------------
ROW_H = 24
ROW_GAP = 2
ROW_STEP = ROW_H + ROW_GAP
LABEL_W = 132  # label gutter; the value right-aligns in the rest of the row
PAD = 8
LABEL_SIZE = 12
HINT_H = 18
STRIP_H = 34

_Row = tuple[str, str, str | None]  # (label, value, action or None)


def _text(
    rid: str,
    value: str,
    rect: list[int],
    *,
    color: str = "text",
    size: int = LABEL_SIZE,
    align: str = "left",
    z: int = 1,
) -> dict[str, Any]:
    return {
        "id": rid,
        "rect": rect,
        "z": z,
        "text": {"value": value, "color": color, "size": size, "align": align},
    }


def _rows(rows: list[_Row], *, top: int | None = None) -> list[dict[str, Any]]:
    """Label/value rows: a tappable surface tile per row, value on the right.

    A row with an action gets the touch (so it's a focus target and cycling it
    is one tap); a read-only row is a flat strip with a muted value.
    """
    out: list[dict[str, Any]] = []
    y = layout.BODY_Y if top is None else top
    for i, (label, value, action) in enumerate(rows):
        tile: dict[str, Any] = {
            "id": f"row-{i}",
            "rect": [layout.BODY_X, y, layout.BODY_W, ROW_H],
            "z": 0,
            "fill": "surface" if action else "bg",
        }
        if action:
            tile["touch"] = {"action": action}
        out.append(tile)
        out.append(
            _text(
                f"row-{i}-label",
                label,
                [layout.BODY_X + PAD, y, LABEL_W, ROW_H],
                color="text" if action else "muted",
            )
        )
        out.append(
            _text(
                f"row-{i}-value",
                value,
                [layout.BODY_X + LABEL_W, y, layout.BODY_W - LABEL_W - PAD, ROW_H],
                color="accent" if action else "muted",
                align="right",
            )
        )
        y += ROW_STEP
    return out


def _strip(
    buttons: list[tuple[str, str, str]], y: int, *, h: int = STRIP_H
) -> list[dict[str, Any]]:
    """A row of equal-width action tiles: ``(id, label, action)`` left to right."""
    out: list[dict[str, Any]] = []
    n = max(1, len(buttons))
    w = (layout.BODY_W - layout.GAP * (n - 1)) // n
    for i, (bid, label, action) in enumerate(buttons):
        x = layout.BODY_X + i * (w + layout.GAP)
        out.append(
            {
                "id": f"btn-{bid}",
                "rect": [x, y, w, h],
                "z": 0,
                "fill": "surface",
                "touch": {"action": action},
            }
        )
        out.append(
            _text(f"btn-{bid}-label", label, [x, y, w, h], color="accent", size=13, align="center")
        )
    return out


def _hint(message: str, y: int) -> dict[str, Any]:
    return _text(
        "hint",
        message,
        [layout.BODY_X, y, layout.BODY_W, HINT_H],
        color="muted",
        size=11,
        align="center",
        z=0,
    )


def _page(
    sid: str,
    title: str,
    regions: list[dict[str, Any]],
    *,
    accent: str = "accent",
) -> dict[str, Any]:
    return {
        "id": sid,
        "background": "bg",
        "chrome": {"kind": "standard", "title": title, "accent": accent},
        "regions": regions,
    }


def _notice(sid: str, title: str, message: str) -> dict[str, Any]:
    """A page that only explains why there's nothing to configure."""
    return _page(
        sid,
        title,
        [
            {
                "id": "content",
                "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"],
                "z": 0,
                "fill": "surface",
            },
            _text(
                "msg",
                message,
                ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"],
                color="muted",
                size=13,
                align="center",
            ),
        ],
    )


def _cycle(choices: list[Any], current: Any) -> Any:
    """The next choice after *current*, wrapping (unknown current -> first)."""
    try:
        index = choices.index(current)
    except ValueError:
        return choices[0]
    return choices[(index + 1) % len(choices)]


def _clip(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[: limit - 1] + "…"


# --- system info ------------------------------------------------------------

# CPU busy needs two /proc/stat samples. Rather than block the HMI loop for a
# sampling interval, keep the previous visit's counters: the first view shows
# "—" and every refresh after that reports the delta since the last look.
_prev_cpu: dict[str, tuple[int, int]] = {}


def sysinfo_screen() -> dict[str, Any]:
    """CPU / memory / thermal telemetry. Tap anywhere to re-sample."""
    from src.services import system_stats as stats

    try:
        snap = stats.snapshot()
    except OSError:
        return _notice("sysinfo", "SYSTEM INFO", "Telemetry unavailable")

    global _prev_cpu
    busy = stats.cpu_percent_from(_prev_cpu, snap.cpu_times).get("cpu")
    _prev_cpu = snap.cpu_times

    freq = f"{max(snap.freqs_mhz):.0f}MHz" if snap.freqs_mhz else "—"
    cpu = f"{snap.cores}x {freq}" + (f"  {busy:.0f}%" if busy is not None else "")
    mem = snap.mem
    total_mb = mem.total_kb // 1024
    mem_txt = f"{mem.used_kb // 1024}/{total_mb}M  {mem.percent:.0f}%" if total_mb else "—"
    temp = f"{max(t for _, t in snap.temps):.0f}°C" if snap.temps else "—"
    load = "  ".join(f"{v:.2f}" for v in snap.load)

    rows: list[_Row] = [
        ("Model", _clip(snap.model, 24), None),
        ("CPU", cpu, None),
        ("Memory", mem_txt, None),
        ("Temp", temp, None),
        ("Load", load, None),
        ("Uptime", stats.format_uptime(snap.uptime_s), None),
    ]
    regions = [
        # The backdrop carries the touch: no row is actionable, so a tap
        # anywhere in the body (or Enter on the ring) re-samples.
        {
            "id": "refresh",
            "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"],
            "z": 0,
            "fill": "bg",
            "touch": {"action": "set:sysinfo:refresh"},
        },
        *_rows(rows),
        _hint("tap to refresh", layout.BODY_Y + len(rows) * ROW_STEP),
    ]
    return _page("sysinfo", "SYSTEM INFO", regions)


# --- display ----------------------------------------------------------------

BRIGHTNESS_STEP = 10


def display_screen() -> dict[str, Any]:
    """Backlight brightness, stepped in 10% notches."""
    from src.services.backlight import discover

    device = discover()
    if device is None:
        return _notice("display", "DISPLAY", "No backlight device")
    try:
        percent = device.percent()
    except OSError:
        percent = 0
    writable = device.writable

    from src.fb.input import DEFAULT_CAL

    calibrated = "yes" if os.path.exists(DEFAULT_CAL) else "NOT CALIBRATED"
    # The step size / read-only state rides on the Brightness row rather than a
    # separate hint line: adding the calibrate button used the last of the body,
    # and a row the page already has costs no height.
    brightness = (
        f"{percent}%  ({BRIGHTNESS_STEP}% steps)" if writable else f"{percent}%  (read-only)"
    )
    rows: list[_Row] = [
        ("Device", _clip(device.name, 22), None),
        ("Brightness", brightness, None),
        ("Touch cal", calibrated, None),
    ]
    strip_y = layout.BODY_Y + len(rows) * ROW_STEP + layout.GAP
    regions = [
        *_rows(rows),
        *_strip(
            [("down", "-", "set:display:down"), ("up", "+", "set:display:up")],
            strip_y,
            h=44,
        ),
        # Calibration is a TOOL, not a one-shot install step: panels drift, screens
        # get replaced, and a rushed first-run pass should be redoable without
        # knowing a systemctl incantation.
        *_strip(
            [("cal", "CALIBRATE TOUCH", "set:display:calibrate")],
            strip_y + 44 + layout.GAP,
            h=44,
        ),
    ]
    return _page("display", "DISPLAY", regions)


# --- clock ------------------------------------------------------------------


def clock_screen() -> dict[str, Any]:
    """Status-bar clock format, timezone and extras, with a live preview."""
    from src.services.prefs import PrefsStore, format_clock

    cfg = PrefsStore().load().clock
    rows: list[_Row] = [
        ("Preview", format_clock(cfg), None),
        ("Format", cfg.format, "set:clock:format"),
        ("Timezone", _clip(cfg.timezone, 20), "set:clock:tz"),
        ("Seconds", "on" if cfg.show_seconds else "off", "set:clock:seconds"),
        ("Date", "on" if cfg.show_date else "off", "set:clock:date"),
    ]
    regions = [*_rows(rows), _hint("tap a row to cycle", layout.BODY_Y + len(rows) * ROW_STEP)]
    return _page("clock", "CLOCK", regions)


# --- theme ------------------------------------------------------------------

_SWATCHES = ("bg", "surface", "accent", "accent2", "text")
SWATCH_H = 40


def theme_screen() -> dict[str, Any]:
    """Palette + night mode, with a swatch strip of the resulting HMI colours."""
    from src.services.theme_prefs import ThemeStore

    choice = ThemeStore().load()
    rows: list[_Row] = [
        ("Palette", _clip(choice.palette, 20), "set:theme:palette"),
        ("Night mode", "on" if choice.night_mode else "off", "set:theme:night"),
    ]
    colors = fb_colors_for(choice)
    swatch_y = layout.BODY_Y + len(rows) * ROW_STEP + layout.GAP
    swatch_w = (layout.BODY_W - layout.GAP * (len(_SWATCHES) - 1)) // len(_SWATCHES)
    regions: list[dict[str, Any]] = list(_rows(rows))
    # A muted plate behind the swatches, each inset by a pixel, so the dark end
    # of a palette (bg/surface) still reads as a swatch and not as a gap.
    regions.append(
        {
            "id": "swatch-plate",
            "rect": [layout.BODY_X, swatch_y, layout.BODY_W, SWATCH_H],
            "z": 0,
            "fill": "muted",
        }
    )
    for i, name in enumerate(_SWATCHES):
        regions.append(
            {
                "id": f"swatch-{name}",
                "rect": [
                    layout.BODY_X + i * (swatch_w + layout.GAP) + 1,
                    swatch_y + 1,
                    swatch_w - 2,
                    SWATCH_H - 2,
                ],
                "z": 1,
                # inline hex so the swatch shows the *selected* palette even
                # before it is applied to the running HMI
                "fill": colors[name],
            }
        )
    regions.append(_hint("applies to the HMI and the TUI", swatch_y + SWATCH_H + layout.GAP))
    return _page("theme", "THEME", regions)


def fb_colors_for(choice: Any) -> dict[str, str]:
    """Map a :class:`~src.services.theme_prefs.ThemeChoice` onto fb colour names.

    The HMI names colours by role (``bg``/``surface``/``accent``/…) while the
    Textual palettes name them by function (``background``/``primary``/…); this
    is the one translation between them. Night mode swaps primary and secondary,
    mirroring :func:`~src.services.theme_prefs.apply_night`.
    """
    from src.services.theme_prefs import DEFAULT_PALETTE, PALETTES

    palette = PALETTES.get(choice.palette, PALETTES[DEFAULT_PALETTE])
    primary, secondary = palette["primary"], palette["secondary"]
    if choice.night_mode:
        primary, secondary = secondary, primary
    return {
        "black": "#000000",
        "white": "#ffffff",
        "bg": palette["background"],
        "surface": palette["surface"],
        "text": palette["text"],
        "muted": palette["muted"],
        "border": palette["border"],
        "accent": primary,
        "accent2": secondary,
    }


def _apply_theme(choice: Any) -> None:
    """Persist a theme choice for both UIs (``theme.json`` + ``fb-colors.json``)."""
    from src.fb.colors import ColorStore
    from src.services.theme_prefs import ThemeStore

    ThemeStore().save(choice)
    ColorStore().save(fb_colors_for(choice))


# --- vpn --------------------------------------------------------------------


def vpn_screen() -> dict[str, Any]:
    """Tailscale state; connect/disconnect hand off to the terminal for auth."""
    from src.services import vpn

    if not vpn.is_installed():
        return _notice("vpn", "VPN", "tailscale not installed")
    # Built on the HMI loop, so this read blocks the panel: keep the timeout
    # short (the Textual screen can afford the default — it runs in a worker).
    status = vpn.read_status(timeout=2.0)
    if not status.available:
        rows: list[_Row] = [("State", "unavailable", None), ("Note", _clip(status.note, 20), None)]
    else:
        rows = [
            ("State", status.backend_state, None),
            ("Address", status.self_ip or "—", None),
            ("Host", _clip(status.hostname, 20), None),
        ]
    buttons = (
        [("down", "Disconnect", "set:vpn:down")]
        if status.connected
        else [("up", "Connect", "set:vpn:up")]
    )
    buttons.append(("refresh", "Refresh", "set:vpn:refresh"))
    strip_y = layout.BODY_Y + len(rows) * ROW_STEP + layout.GAP
    regions = [
        *_rows(rows),
        *_strip(buttons, strip_y),
        _hint("connect runs in the terminal", strip_y + STRIP_H + layout.GAP),
    ]
    return _page("vpn", "VPN", regions)


# --- jobs -------------------------------------------------------------------


def jobs_screen(terminals: list[tuple[int, str, bool]] | None = None) -> dict[str, Any]:
    """Everything running in the background, from both sources.

    *terminals* are the runtime's detached HMI terminals as
    ``(job_id, title, running)`` — only the runtime can see those, so it passes
    them in (see ``Runtime._jobs_screen``). Tapping one **reattaches** it, which
    is how you read a finished scan's output; Back inside the terminal then kills
    and forgets it.

    The rest come from the process-wide :data:`src.services.jobs.registry` — the
    table ``run_detached`` records into. Those have no output to show, so tapping
    one kills it.
    """
    import time

    from src.services.jobs import registry

    jobs = registry.list()
    terminals = terminals or []
    if not jobs and not terminals:
        return _notice("jobs", "JOBS", "No background jobs")

    now = time.time()
    # A job finishing doesn't repaint this page (it's a snapshot like every other
    # built screen), so give it a way to re-read without leaving and coming back.
    items: list[dict[str, Any]] = [
        {
            "id": "refresh",
            "label": "Refresh",
            "action": "set:jobs:refresh",
            "color": "accent",
            "icon": "reboot",
            "icon_color": "#2ee66e",
        }
    ]
    # A running job's waveform glows green; a finished one greys out — the icon
    # carries the same run/done state the badge and label colour do.
    items += [
        {
            "id": f"term-{job_id}",
            "label": _clip(title, 28),
            "action": f"set:jobs:open:{job_id}",
            "badge": "run" if running else "done",
            "icon": "jobs",
            "icon_color": "#2ee66e" if running else "#6c6782",
            "color": "text" if running else "muted",
        }
        for job_id, title, running in terminals
    ]
    items += [
        {
            "id": str(job.pid),
            "label": _clip(f"{job.name}  ({_age(now - job.started_at)})", 30),
            "action": f"set:jobs:kill:{job.pid}",
            "badge": f"pid {job.pid}",
            "icon": "jobs",
            "icon_color": "#9d7bff",
        }
        for job in jobs
    ]
    return {
        "id": "jobs",
        "background": "bg",
        "chrome": {"kind": "nav", "title": "JOBS", "accent": "accent"},
        "regions": [
            {
                "id": "grid",
                "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"],
                "grid": {"columns": 1, "rows": 4, "gap": "GAP", "text_size": 12},
            }
        ],
        "items": items,
    }


def _age(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    return f"{seconds // 3600}h{(seconds % 3600) // 60:02d}m"


# --- screensaver + boot splash ----------------------------------------------

_MODE_LABELS = {"matrix": "Matrix rain", "skull": "Jack", "off": "off"}


def screensaver_screen() -> dict[str, Any]:
    """Everywhere the rain shows up: on idle, and over the HMI's own startup.

    One page for both because it is one renderer and one look — splitting them
    would mean two settings tiles that each cycle the same three mode names.
    """
    from src.services.prefs import PrefsStore

    prefs = PrefsStore().load()
    cfg = prefs.screensaver
    boot = prefs.boot_splash
    idle = f"{cfg.idle_seconds}s" if cfg.idle_seconds < 60 else f"{cfg.idle_seconds // 60}m"
    rows: list[_Row] = [
        ("Idle mode", _MODE_LABELS.get(cfg.mode, cfg.mode), "set:saver:mode"),
        ("Idle after", idle if cfg.enabled else "—", "set:saver:idle"),
        ("Dim to", f"{cfg.dim_percent}%" if cfg.enabled else "—", "set:saver:dim"),
        ("Boot splash", _MODE_LABELS.get(boot.mode, boot.mode), "set:saver:boot"),
        ("Splash for", _seconds(boot.seconds) if boot.enabled else "—", "set:saver:bootsecs"),
    ]
    regions = [
        *_rows(rows),
        _hint("on idle, and while the HMI starts", layout.BODY_Y + len(rows) * ROW_STEP),
    ]
    return _page("screensaver", "SCREENSAVER", regions)


def _seconds(value: float) -> str:
    """``2.0`` -> ``2s``, ``1.5`` -> ``1.5s`` (no trailing ``.0`` on the panel)."""
    return f"{value:g}s"


# --- input map --------------------------------------------------------------

_DEADZONES = [50, 100, 150, 200, 250, 300, 350, 400, 450]
_CENTERS = list(range(460, 581, 8))
_REPEATS = [60, 80, 100, 120, 160, 200, 300]
_STEPS = [8, 16, 24, 32, 48, 64]
_STICK_DIRS = ("up", "down", "left", "right")


def _key_label(key: str) -> str:
    """``KEY_PAGEUP`` -> ``PAGEUP``; unbound reads as a dash."""
    return key.removeprefix("KEY_") if key else "—"


def input_screen() -> dict[str, Any]:
    """Every remappable control, one tappable row per binding (paginated).

    Writes ``input-map.json`` on each change — ``cyberdeck-inputd`` hot-reloads
    it, so a remap takes effect without restarting anything or reflashing the
    controller.
    """
    from src.services.input_settings import BUTTON_LABELS, BUTTON_ORDER, InputSettingsStore

    cfg = InputSettingsStore().load()
    items: list[dict[str, Any]] = [
        {
            "id": f"btn-{name}",
            "label": _clip(BUTTON_LABELS[name], 22),
            "action": f"set:input:button:{name}",
            "badge": _key_label(cfg.buttons[name]),
        }
        for name in BUTTON_ORDER
    ]
    items += [
        {
            "id": f"stick-{direction}",
            "label": f"Stick {direction.capitalize()}",
            "action": f"set:input:stick:{direction}",
            "badge": _key_label(getattr(cfg.stick, direction)),
        }
        for direction in _STICK_DIRS
    ]
    items += [
        {
            "id": "stick-invert",
            "label": "Stick Invert Y",
            "action": "set:input:stick:invert_y",
            "badge": "on" if cfg.stick.invert_y else "off",
        },
        {
            "id": "stick-deadzone",
            "label": "Stick Deadzone",
            "action": "set:input:stick:deadzone",
            "badge": str(cfg.stick.deadzone),
        },
        {
            "id": "stick-center",
            "label": "Stick Center",
            "action": "set:input:stick:center",
            "badge": str(cfg.stick.center),
        },
        {
            "id": "stick-repeat",
            "label": "Stick Repeat",
            "action": "set:input:stick:repeat_ms",
            "badge": f"{cfg.stick.repeat_ms}ms",
        },
        {
            "id": "pot-mode",
            "label": "Knob Mode",
            "action": "set:input:pot:mode",
            "badge": cfg.pot.mode,
        },
        {
            "id": "pot-up",
            "label": "Knob CW",
            "action": "set:input:pot:up",
            "badge": _key_label(cfg.pot.up),
        },
        {
            "id": "pot-down",
            "label": "Knob CCW",
            "action": "set:input:pot:down",
            "badge": _key_label(cfg.pot.down),
        },
        {
            "id": "pot-step",
            "label": "Knob Step",
            "action": "set:input:pot:step",
            "badge": str(cfg.pot.step),
        },
    ]
    return {
        "id": "input",
        "background": "bg",
        "chrome": {"kind": "nav", "title": "INPUT MAP", "accent": "accent"},
        "regions": [
            {
                "id": "grid",
                "rect": ["BODY_X", "BODY_Y", "BODY_W", "BODY_H"],
                "grid": {"columns": 1, "rows": 5, "gap": "GAP", "text_size": 12},
            }
        ],
        "items": items,
    }


# --- dispatch ---------------------------------------------------------------

_BUILDERS = {
    "sysinfo": sysinfo_screen,
    "display": display_screen,
    "clock": clock_screen,
    "theme": theme_screen,
    "vpn": vpn_screen,
    "jobs": jobs_screen,
    "screensaver": screensaver_screen,
    "input": input_screen,
}


def settings_screen(name: str) -> dict[str, Any] | None:
    """The settings page called *name*, or None if this module doesn't own it."""
    builder = _BUILDERS.get(name)
    return builder() if builder is not None else None


def set_command(rest: str) -> tuple[str, str] | None:
    """``(command, title)`` for a setting op that needs a real terminal.

    Only tailscale needs one: ``tailscale up`` can print an auth URL and wait,
    which a background call would swallow.
    """
    from src.services import vpn

    if rest == "vpn:up":
        return vpn.UP_COMMAND, "tailscale up"
    if rest == "vpn:down":
        return vpn.DOWN_COMMAND, "tailscale down"
    return None


def set_action(rest: str) -> dict[str, Any] | None:
    """Perform ``set:`` op *rest* and return its page rebuilt, or None if unknown.

    *rest* is ``<page>:<op>[:<arg>]``. Every op is a single edit (cycle a value,
    step brightness, kill a job) applied to the same store the Textual UI uses,
    then persisted — there is no separate Save step, so there is no way to leave
    the page with unsaved edits.
    """
    page, _, op = rest.partition(":")
    handler = _OPS.get(page)
    if handler is None:
        return None
    return handler(op)


def _op_sysinfo(op: str) -> dict[str, Any] | None:
    return sysinfo_screen() if op == "refresh" else None


def _op_display(op: str) -> dict[str, Any] | None:
    from src.services.backlight import discover

    device = discover()
    if device is None:
        return display_screen()
    delta = BRIGHTNESS_STEP if op == "up" else -BRIGHTNESS_STEP if op == "down" else 0
    if delta:
        # A read-only backlight (no root) just doesn't move — the page's hint
        # already says so, and the rebuilt page shows the unchanged value.
        with contextlib.suppress(OSError):
            device.set_percent(device.percent() + delta)
    return display_screen()


def _op_clock(op: str) -> dict[str, Any] | None:
    from src.services.prefs import CLOCK_FORMATS, TIMEZONES, PrefsStore

    store = PrefsStore()
    prefs = store.load()
    clock = prefs.clock
    if op == "format":
        clock.format = _cycle(CLOCK_FORMATS, clock.format)
    elif op == "tz":
        clock.timezone = _cycle(TIMEZONES, clock.timezone)
    elif op == "seconds":
        clock.show_seconds = not clock.show_seconds
    elif op == "date":
        clock.show_date = not clock.show_date
    else:
        return None
    store.save(prefs)
    return clock_screen()


def _op_theme(op: str) -> dict[str, Any] | None:
    from src.services.theme_prefs import PALETTE_NAMES, ThemeStore

    choice = ThemeStore().load()
    if op == "palette":
        choice.palette = _cycle(PALETTE_NAMES, choice.palette)
    elif op == "night":
        choice.night_mode = not choice.night_mode
    else:
        return None
    _apply_theme(choice)
    return theme_screen()


def _op_vpn(op: str) -> dict[str, Any] | None:
    # up/down are terminal ops (see set_command); everything else re-reads.
    return vpn_screen() if op in ("refresh", "up", "down") else None


def _op_jobs(op: str) -> dict[str, Any] | None:
    """Registry-only jobs ops.

    In the HMI the runtime claims every ``set:jobs:`` action before this is
    reached (only it can see detached terminals, and only it can reattach one);
    this is the path for any other caller of :func:`set_action`.
    """
    from src.services.jobs import registry

    action, _, arg = op.partition(":")
    if action == "kill" and arg.isdigit():
        registry.kill(int(arg))
    elif action != "refresh":
        return None
    return jobs_screen()


def _op_saver(op: str) -> dict[str, Any] | None:
    """Idle screensaver + boot splash ops (one page, one store, see the builder)."""
    from src.services.prefs import (
        DIM_CHOICES,
        IDLE_CHOICES,
        SCREENSAVER_MODES,
        SPLASH_SECONDS,
        PrefsStore,
    )

    store = PrefsStore()
    prefs = store.load()
    saver = prefs.screensaver
    if op == "mode":
        saver.mode = _cycle(SCREENSAVER_MODES, saver.mode)
    elif op == "idle":
        saver.idle_seconds = _cycle(IDLE_CHOICES, saver.idle_seconds)
    elif op == "dim":
        saver.dim_percent = _cycle(DIM_CHOICES, saver.dim_percent)
    elif op == "boot":
        prefs.boot_splash.mode = _cycle(SCREENSAVER_MODES, prefs.boot_splash.mode)
    elif op == "bootsecs":
        prefs.boot_splash.seconds = _cycle(SPLASH_SECONDS, prefs.boot_splash.seconds)
    else:
        return None
    store.save(prefs)
    return screensaver_screen()


def _op_input(op: str) -> dict[str, Any] | None:
    from src.services.input_settings import (
        BUTTON_ORDER,
        KEY_CHOICES,
        POT_MODES,
        InputDeviceConfig,
        InputSettingsStore,
    )

    section, _, field = op.partition(":")
    store = InputSettingsStore()
    cfg = store.load()
    if section == "button" and field in BUTTON_ORDER:
        cfg.buttons[field] = _cycle(KEY_CHOICES, cfg.buttons[field])
    elif section == "stick" and field in _STICK_DIRS:
        setattr(cfg.stick, field, _cycle(KEY_CHOICES, getattr(cfg.stick, field)))
    elif section == "stick" and field == "invert_y":
        cfg.stick.invert_y = not cfg.stick.invert_y
    elif section == "stick" and field == "deadzone":
        cfg.stick.deadzone = _cycle(_DEADZONES, cfg.stick.deadzone)
    elif section == "stick" and field == "center":
        cfg.stick.center = _cycle(_CENTERS, cfg.stick.center)
    elif section == "stick" and field == "repeat_ms":
        cfg.stick.repeat_ms = _cycle(_REPEATS, cfg.stick.repeat_ms)
    elif section == "pot" and field == "mode":
        cfg.pot.mode = _cycle(POT_MODES, cfg.pot.mode)
    elif section == "pot" and field in ("up", "down"):
        setattr(cfg.pot, field, _cycle(KEY_CHOICES, getattr(cfg.pot, field)))
    elif section == "pot" and field == "step":
        cfg.pot.step = _cycle(_STEPS, cfg.pot.step)
    else:
        return None
    # Re-validate through the model so a cycled value can never write a map the
    # daemon would reject, then save (the daemon hot-reloads the file).
    store.save(InputDeviceConfig.model_validate(cfg.model_dump()))
    return input_screen()


_OPS = {
    "sysinfo": _op_sysinfo,
    "display": _op_display,
    "clock": _op_clock,
    "theme": _op_theme,
    "vpn": _op_vpn,
    "jobs": _op_jobs,
    "saver": _op_saver,
    "input": _op_input,
}
