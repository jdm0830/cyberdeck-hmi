# CyberDeck framebuffer HMI — runtime loop

"""Drive the HMI: load a screen, render it, dispatch input, keep the glass lit.

The loop is deliberately tiny: ``poll`` the :class:`~src.fb.input.InputReader`
(with a short timeout so every tick also calls ``fb.unblank()`` — the console
blank timer powers the fbtft panel down otherwise), then dispatch:

- :class:`~src.fb.input.TouchTap` — :func:`~src.fb.input.hit_test` the current
  screen and fire the region's ``touch.action``.
- :class:`~src.fb.input.Nav` / :class:`~src.fb.input.Scroll` — cycle focus
  through the touch-actionable regions (a focus ring is drawn over the region);
  :class:`~src.fb.input.Select` fires the focused action, :class:`~src.fb.input.Back`
  navigates back. A :class:`~src.fb.input.Key` from a typing keyboard drives the
  same navigation (arrows/Enter/Esc), and in the terminal goes to the PTY.

Actions: ``screen:<name>`` shows a built screen (``screen_source``) or loads
``<screens_dir>/<name>.yaml``, with the previous screen on a history stack for
``esc``; ``set:<page>:<op>`` applies a settings edit and repaints the page in
place; ``ed:<op>`` edits the open command line (:mod:`src.fb.editline`);
anything else is handed to the ``on_action`` callback so the service layer stays
pluggable.

``run:<cat>:<tool>`` goes through the line editor rather than straight to a PTY:
the catalogue command is a starting point, and the deck is useless without a way
to give ``nmap`` a target. The edited line is remembered per tool
(:mod:`src.services.command_history`) and offered again next time.

Entrypoint (deck)::

    python -m src.fb.runtime --screen screens/menu.yaml
"""

from __future__ import annotations

import argparse
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from src.fb import layout
from src.fb.bindings import Provider, binding_keys, render_template
from src.fb.canvas import start_numpy_preload
from src.fb.colors import ColorStore, resolve_color
from src.fb.compositor import Compositor
from src.fb.input import (
    DEFAULT_CAL,
    Back,
    Event,
    InputReader,
    Key,
    Nav,
    Scroll,
    Select,
    Soft,
    TouchTap,
    hit_test,
    key_to_bytes,
)
from src.fb.loader import load_screen
from src.fb.modal import Modal, build_modal, modal_box
from src.fb.models import RegionDef, ScreenDef
from src.fb.paginate import expand, page_count

if TYPE_CHECKING:
    from src.fb.screensaver import Screensaver

logger = logging.getLogger(__name__)

TICK = 0.05  # input poll timeout
UNBLANK_INTERVAL = 5.0  # seconds between FBIOBLANK pokes (console blank timer is minutes)
FOCUS_COLOR = "accent2"
FOCUS_THICKNESS = 3
# fbtft transmits to the SPI panel on a workqueue; pwrite returns instantly but
# floods that queue if issued faster than the ~30fps panel drains it, hard-
# hanging the kernel (watchdog reset). So focus repaints are DEBOUNCED: while a
# key/joystick is held (nav events keep arriving) we don't repaint until motion
# settles (FOCUS_SETTLE), with a slow FOCUS_MAX_INTERVAL heartbeat so a long hold
# still shows progress. An isolated press repaints promptly via the heartbeat.
FOCUS_SETTLE = 0.12
FOCUS_MAX_INTERVAL = 0.4
ANIM_FPS = 1.5  # icon animation frame rate (gentle broadcast pulse)
# Each detached tool holds a PTY fd + emulator; cap it so a stuck "background
# everything" habit can't exhaust the runtime's descriptors.
MAX_BACKGROUND = 4
# Kept as a literal rather than imported: `src.fb.editline` pulls in the terminal
# (and so pyte) and there is no reason to pay that at import time. A test holds
# the two in sync.
EDIT_SCREEN_ID = "editline"


def _monotonic() -> float:
    import time

    return time.monotonic()


def _safe_provider(fn: Callable[[], str] | None) -> str:
    """Call a provider for a presence check; empty string on absence/failure."""
    if fn is None:
        return ""
    try:
        return fn()
    except Exception:  # noqa: BLE001
        return ""


@dataclass
class EditSession:
    """An open line edit: the buffer, the keyboard layer, and what to do on RUN.

    Deliberately generic. Today the runtime opens one for ``run:<cat>:<tool>``,
    but ``on_submit`` is just a callable taking the finished line — the same
    editor is what a host prompt or a passphrase entry will use.

    ``keys`` is whether the on-screen keyboard is up. It starts *down* whenever a
    real keyboard is attached: typing on the deck is expected to happen on a
    paired Bluetooth keyboard, and the keys on glass are the fallback for when
    there isn't one — so they shouldn't be eating four fifths of a 2.8" panel
    that the command itself could be using.
    """

    title: str
    line: Any  # editline.LineEdit (imported lazily; the module pulls in Pillow)
    on_submit: Callable[[str], None]
    layer: str = "abc"
    keys: bool = True


@dataclass
class _Live:
    """A region whose text has ``{binding}`` placeholders to keep current."""

    region: RegionDef
    template: str  # the original value, e.g. "{mem} {batt} {clock}"
    interval: float | None  # seconds between refreshes; None = resolve once
    last: str  # last rendered value (dirty-check to avoid needless SPI writes)
    due: float  # monotonic time of the next refresh


class Runtime:
    """Owns the current screen, the focus ring, navigation and dispatch."""

    def __init__(
        self,
        fb,  # noqa: ANN001 — FrameBuffer or any .width/.height/.blit_*/.unblank
        reader: InputReader,
        *,
        screens_dir: str | Path = "screens",
        prefs: dict[str, str] | None = None,
        assets_dir: str | Path | None = None,
        on_action: Callable[[str], None] | None = None,
        providers: dict[str, Provider] | None = None,
        time_fn: Callable[[], float] | None = None,
        category_source: Callable[[str], dict] | None = None,
        tool_source: Callable[[str, str], dict] | None = None,
        screen_source: Callable[[str], dict | None] | None = None,
        command_source: Callable[[str, str], tuple[str, str] | None] | None = None,
        power_exec: Callable[[str], None] | None = None,
        net_exec: Callable[[str], None] | None = None,
        ctl_action: Callable[[str], dict | None] | None = None,
        bt_action: Callable[[str], dict | None] | None = None,
        bt_pair_command: Callable[[str], str] | None = None,
        settings_action: Callable[[str], dict | None] | None = None,
        settings_command: Callable[[str], tuple[str, str] | None] | None = None,
        screensaver: Screensaver | None = None,
        command_store: Any | None = None,
    ) -> None:
        self.fb = fb
        self.reader = reader
        self.screens_dir = Path(screens_dir)
        self.prefs = prefs
        self.comp = (
            Compositor(fb, prefs) if assets_dir is None else Compositor(fb, prefs, assets_dir)
        )
        self.on_action = on_action
        self.providers = providers or {}
        self._now = time_fn or _monotonic
        self.category_source = category_source
        self.tool_source = tool_source
        self.screen_source = screen_source
        self.command_source = command_source
        self.power_exec = power_exec
        self.net_exec = net_exec
        self.ctl_action = ctl_action
        self.bt_action = bt_action
        self.bt_pair_command = bt_pair_command
        self.settings_action = settings_action
        self.settings_command = settings_command
        self.saver = screensaver
        # CommandHistoryStore; None keeps every run at its catalogue default.
        self.command_store = command_store
        self.terminal = None  # active TerminalController while a tool is running
        self.edit: EditSession | None = None  # open line edit (the editor screen)
        # Detached tools, keyed by job id: still pumping, off-panel, listed on Jobs.
        self.background: dict[int, Any] = {}
        self._next_job_id = 0
        self._activity = self._now()  # monotonic time of the last input event
        self.source: ScreenDef | None = None  # as loaded (grid + items intact)
        self.screen: ScreenDef | None = None  # expanded for the current page
        self.screen_path: Path | None = None
        self._loc: Path | ScreenDef | None = None  # current restorable location
        self.page = 0
        self.pages = 1
        self.history: list[Path | ScreenDef] = []
        self.focusables: list[RegionDef] = []
        self.live: list[_Live] = []
        self.anim: list[RegionDef] = []  # icon regions with >1 frame
        # Last status-strip snapshot, and when to look again (see _refresh_statusbar).
        self._sb_values: dict[str, str] | None = None
        self._sb_due = 0.0
        self.focus: int | None = None  # logical focus (updated instantly by input)
        self._shown_focus: int | None = None  # focus currently painted on the panel
        self._last_focus_blit = 0.0  # monotonic time of the last focus repaint
        self._nav_at = 0.0  # monotonic time of the last nav event (debounce)
        self.modal: ScreenDef | None = None  # resolved overlay while a dialog is open
        # Touch calibration runs as a SCREEN in this loop, not a separate process
        # seizing /dev/fb0 — see src/fb/calibrate.py for why that matters.
        self.calibration = None
        self._modal_cb: Callable[[bool], None] | None = None
        self.running = False

    # --- navigation -----------------------------------------------------------

    def show(self, path: str | Path, *, push: bool = True) -> None:
        """Load, render and make *path* the current screen (page reset to 0)."""
        path = Path(path)
        self._enter(load_screen(path), loc=path, push=push)

    def _show_built(self, screen_dict: dict) -> None:
        """Show a screen built in memory (dynamic Explore category/tool, etc.).

        Runs the same ``chrome`` + token pipeline as the loader so a built
        screen is indistinguishable downstream, then enters it with its resolved
        source as the history location — so Back restores it without a rebuild,
        letting one built screen open another (category → tool).
        """
        source = ScreenDef.model_validate(layout.apply(screen_dict)).resolve()
        self._enter(source, loc=source, push=True)

    def _reshow(self, screen_dict: dict) -> None:
        """Rebuild a built screen in place (no history push) — for live refreshes.

        Page and focus are carried over: a rebuild is the *same* screen with
        fresher values (a toggled setting, a connected device), so it must not
        throw the user back to page 1 or drop the focus ring mid-edit.
        """
        page, focus = self.page, self.focus
        source = ScreenDef.model_validate(layout.apply(screen_dict)).resolve()
        self._enter(source, loc=source, push=False, page=page)
        if focus is not None and focus < len(self.focusables):
            self._set_focus(focus)

    def _enter(
        self, source: ScreenDef, *, loc: Path | ScreenDef, push: bool, page: int = 0
    ) -> None:
        """Make *source* current; remember *loc* so Back can restore it.

        A location is either a file ``Path`` (reloaded on Back) or an already
        resolved ``ScreenDef`` (a built screen, re-rendered as-is). This is the
        one place the current screen and history are updated. *page* is clamped
        to what the new source actually has (an in-place rebuild can shrink it).
        """
        if push and self._loc is not None:
            self.history.append(self._loc)
        if self.edit is not None and source.id != EDIT_SCREEN_ID:
            self.edit = None  # navigated off the editor (Back, or anywhere else)
        self.source = source
        self._loc = loc
        self.screen_path = loc if isinstance(loc, Path) else None
        self.pages = page_count(source)
        self.page = max(0, min(page, self.pages - 1))
        self._render_page()

    def _render_page(self) -> None:
        """Expand the source screen at the current page, refresh focus, render."""
        assert self.source is not None
        self.screen = expand(self.source, self.page)
        self._inject_statusbar()
        # D-pad focus cycles body + bottom-bar targets; the status strip is a
        # tap-only strip (its network icon isn't in the button cycle).
        self.focusables = sorted(
            (
                r
                for r in self.screen.regions
                if r.touch is not None and r.rect[1] >= layout.STATUSBAR_H  # type: ignore[index]
            ),
            key=lambda r: (r.rect[1], r.rect[0]),  # type: ignore[index]  # resolved
        )
        self.focus = None
        self._shown_focus = None  # full render clears any ring; nothing focused yet
        self._bind_live()  # resolve {clock}/{net}/... into the frame before painting
        self.comp.render(self.screen)

    _SB_KEYS = ("netstate", "batt", "clipcount", "jobs", "clock", "bt")
    SB_INTERVAL = 3.0  # seconds between status-strip re-reads (drawing only on a change)

    def _inject_statusbar(self) -> None:
        """Add the live status-strip segments for screens that have a status bar.

        Presence is decided from a one-shot provider snapshot (no battery →
        no battery icon; empty clipboard → none). Text stays a binding so
        :meth:`_bind_live` keeps it current. Screens without a status bar
        (e.g. an overlay) are left untouched.
        """
        assert self.screen is not None
        if not any(r.id == "statusbar" for r in self.screen.regions):
            return  # no status bar on this screen (e.g. an overlay)
        # network + clock always show; battery/clipboard/jobs only when present.
        values = {k: _safe_provider(self.providers.get(k)) for k in self._SB_KEYS}
        self._sb_values = values  # the baseline :meth:`_refresh_statusbar` diffs against
        for spec in layout.build_statusbar(values):
            self.screen.regions.append(RegionDef.model_validate(spec))

    def _refresh_statusbar(self, now: float) -> None:
        """Rebuild the status strip when what it reports has changed.

        Without this the strip is frozen from the moment the screen was built:
        an icon's ``state`` is resolved once in :meth:`_bind_regions`, and which
        icons exist at all is decided from a one-shot snapshot above. So
        associating Wi-Fi or connecting a Bluetooth device left the panel
        showing a grey radio until some *navigation* happened to rebuild the
        screen — the bug being that the deck looked disconnected while working.

        Rebuilding the whole strip rather than patching one icon covers both
        halves: a radio that changed state, and an icon that should now exist.
        It only runs when the snapshot actually differs, so the usual tick is a
        few cheap provider reads and no drawing at all.
        """
        if self.screen is None or now < self._sb_due:
            return
        self._sb_due = now + self.SB_INTERVAL
        if not any(r.id == "statusbar" for r in self.screen.regions):
            return
        values = {k: _safe_provider(self.providers.get(k)) for k in self._SB_KEYS}
        if values == self._sb_values:
            return
        self._sb_values = values
        stale = {r.id for r in self.screen.regions if r.id.startswith("sb-")}
        self.screen.regions = [r for r in self.screen.regions if r.id not in stale]
        self.live = [live for live in self.live if live.region.id not in stale]
        self.anim = [r for r in self.anim if r.id not in stale]
        fresh = [RegionDef.model_validate(spec) for spec in layout.build_statusbar(values)]
        self.screen.regions.extend(fresh)
        self._bind_regions(fresh)
        # The strip spans the panel, so repainting it is a full-width blit —
        # the one write shape that can't flood the fbtft SPI path.
        box = self.comp.paint_region(self.screen, "statusbar")
        if box is not None:
            self._blit_bands([box])

    def _bind_live(self) -> None:
        """Find live text regions, resolve them once, and arm their refreshes.

        Runs after :func:`expand` (so ``{page}`` is already gone) and before the
        full render, so the first frame already shows real values — no literal
        ``{clock}`` flash. Regions with a ``refresh`` keep updating; those with a
        binding but no ``refresh`` are resolved once here and never again.
        """
        assert self.screen is not None
        self.live = []
        self.anim = []
        self._bind_regions(self.screen.regions)

    def _bind_regions(self, regions: list[RegionDef]) -> None:
        """Resolve *regions*' bindings and arm their refreshes, appending to
        ``live``/``anim``.

        Split out of :meth:`_bind_live` so the status strip can be re-bound on
        its own. It must not be re-run over the whole screen: resolving writes
        the rendered value back into ``region.text``, so a second pass would see
        ``12:34`` instead of ``{clock}``, find no binding, and quietly drop the
        region from ``live``. Only ``_Live.template`` still holds the original.
        """
        now = self._now()
        for region in regions:
            # Icons carry a {netstate}-style state binding. It is resolved here
            # rather than per-tick; :meth:`_refresh_statusbar` re-runs this for
            # the strip when the underlying state actually changes.
            if region.icon is not None:
                if self.providers:
                    state = region.icon.get("state")
                    if isinstance(state, str) and binding_keys(state, self.providers):
                        region.icon["state"] = render_template(state, self.providers)
                # Animate only icons that are actually "live" — a disconnected
                # (grey) RSS icon holds still; a connected one broadcasts.
                if int(region.icon.get("frames", 1)) > 1 and region.icon.get("state", "on") in (
                    "on",
                    "eth",
                ):
                    self.anim.append(region)
                continue
            if not self.providers or region.text is None:
                continue
            template = region.text.get("value", "")
            if not isinstance(template, str) or not binding_keys(template, self.providers):
                continue
            value = render_template(template, self.providers)
            region.text["value"] = value
            self.live.append(
                _Live(region, template=template, interval=region.refresh, last=value, due=now)
            )

    # --- modal overlay --------------------------------------------------------

    def open_modal(self, modal: Modal, on_result: Callable[[bool], None]) -> None:
        """Paint *modal* over the current frame; route input to it until closed.

        The underlying screen stays in the canvas — only the modal box is drawn
        and blitted. ``on_result`` is called with True (confirm) or False
        (cancel) when the dialog closes.
        """
        self.modal = ScreenDef.model_validate(layout.apply(build_modal(modal))).resolve()
        self._modal_cb = on_result
        self.comp.render_overlay(self.modal.regions, modal_box())

    def close_modal(self, confirmed: bool) -> None:
        """Dismiss the modal, restore the underlying screen, fire the callback."""
        cb = self._modal_cb
        self.modal = None
        self._modal_cb = None
        self._render_page()  # repaint the underlying screen over the overlay
        if cb is not None:
            cb(confirmed)

    def _handle_modal(self, event: Event) -> None:
        """While a modal is open: taps hit its buttons, Select=confirm, Back=cancel."""
        assert self.modal is not None
        if isinstance(event, TouchTap):
            region = hit_test(self.modal, event.x, event.y)
            if region is not None:
                self.close_modal(region.touch["action"] == "modal:confirm")  # type: ignore[index]
        elif isinstance(event, Select):
            self.close_modal(True)
        elif isinstance(event, Back):
            self.close_modal(False)
        elif isinstance(event, Key):
            if event.keysym == "enter":
                self.close_modal(True)
            elif event.keysym == "esc":
                self.close_modal(False)

    def tick(self, now: float | None = None) -> None:
        """Advance animations + re-evaluate due live regions; blit only changes.

        Every push here goes through :meth:`_blit_bands`, so the writes are
        full-width. This is the one repaint path that runs *forever* — the
        status strip's RSS icon animates for as long as the deck is connected —
        which makes it the last place a partial-width blit should survive: those
        are what flood the fbtft SPI path (see ``error:fbtft-partial-blit-wedge``).
        """
        if self.modal is not None or self.screen is None:
            return  # freeze while a dialog owns the screen
        if self.calibration is not None:
            # Calibration paints the whole panel directly, so the live status
            # strip must not repaint over it. The WiFi icon sits in the top-right
            # corner — exactly where a calibration target goes — and was drawing
            # over the target the user was being asked to tap.
            return
        now = self._now() if now is None else now
        self._refresh_statusbar(now)
        boxes: list[tuple[int, int, int, int]] = []
        for region in self.anim:
            frames = int(region.icon.get("frames", 1))  # type: ignore[union-attr]
            frame = int(now * ANIM_FPS) % frames
            if region.icon.get("frame") != frame:  # type: ignore[union-attr]
                region.icon["frame"] = frame  # type: ignore[index]
                box = self.comp.paint_region(self.screen, region.id)
                if box is not None:
                    boxes.append(box)
        for live in self.live:
            if live.interval is None or now < live.due:
                continue
            live.due = now + live.interval
            value = render_template(live.template, self.providers)
            if value == live.last:
                continue
            live.last = value
            live.region.text["value"] = value  # type: ignore[index]  # text is not None
            box = self.comp.paint_region(self.screen, live.region.id)
            if box is not None:
                boxes.append(box)
        self._blit_bands(boxes)

    def _turn_page(self, delta: int) -> None:
        """Clamp to [0, pages-1]; re-expand + full render on an actual change."""
        new = max(0, min(self.page + delta, self.pages - 1))
        if new != self.page:
            self.page = new
            self._render_page()

    def back(self) -> None:
        """Return to the previous screen (no-op at the root).

        A file location is reloaded; a built location is re-entered from its
        stored source (no rebuild), so category/tool depth restores correctly.
        """
        if not self.history:
            return
        loc = self.history.pop()
        if isinstance(loc, Path):
            self.show(loc, push=False)
        else:
            self._enter(loc, loc=loc, push=False)

    def dispatch(self, action: str) -> None:
        """``screen:<name>`` navigates, ``page:*`` paginates, else ``on_action``."""
        if action == "screen:jobs":
            self._show_built(self._jobs_screen())  # runtime-owned (see _jobs_screen)
        elif action.startswith("screen:"):
            name = action.split(":", 1)[1]
            built = self.screen_source(name) if self.screen_source else None
            if built is not None:
                self._show_built(built)
            else:
                self.show(self.screens_dir / f"{name}.yaml")
        elif action == "page:next":
            self._turn_page(1)
        elif action == "page:prev":
            self._turn_page(-1)
        elif action == "back":
            self.back()
        elif action.startswith("cat:") and self.category_source is not None:
            self._show_built(self.category_source(action.split(":", 1)[1]))
        elif action.startswith("tool:") and self.tool_source is not None:
            _, cat_id, tool_id = action.split(":", 2)
            self._show_built(self.tool_source(cat_id, tool_id))
        elif action.startswith("run:"):
            _, cat_id, tool_id = action.split(":", 2)
            self._open_terminal(cat_id, tool_id)
        elif action == "set:display:calibrate":
            self._start_calibration()
        elif action.startswith("get:"):
            _, cat_id, tool_id = action.split(":", 2)
            self._confirm_install(cat_id, tool_id)
        elif action.startswith("pow:"):
            self._confirm_power(action.split(":", 1)[1])
        elif action.startswith("net:"):
            self._confirm_net(action.split(":", 1)[1])
        elif action.startswith("ctl:"):
            self._confirm_ctl(action.split(":", 1)[1])
        elif action.startswith("bt:"):
            self._handle_bt(action.split(":", 1)[1])
        elif action.startswith("set:"):
            self._handle_set(action.split(":", 1)[1])
        elif action.startswith("ed:"):
            self._handle_edit(action.split(":", 1)[1])
        elif action.startswith("clip:"):
            self._show_clip_entry(int(action.split(":", 1)[1]))
        elif self.on_action is not None:
            self.on_action(action)
        else:
            logger.info("unhandled action: %s", action)

    def _show_clip_entry(self, index: int) -> None:
        """Show a clipboard entry's full value in the (already-built) modal."""
        from src.services.clipboard import ClipboardStore

        try:
            entries = ClipboardStore().load().entries
        except Exception:  # noqa: BLE001
            entries = []
        if not 0 <= index < len(entries):
            return
        value = entries[index].value.replace("\n", " ").strip()
        self.open_modal(
            Modal(title="Clipboard", message=value[:80], cancel_label=None, confirm_label="Close"),
            on_result=lambda _ok: None,
        )

    # --- line editor ----------------------------------------------------------

    def open_editor(self, title: str, text: str, on_submit: Callable[[str], None]) -> None:
        """Edit a prefilled line, then hand it to *on_submit*.

        The editor is an ordinary built screen — its keys are regions with
        ``ed:`` touch actions — so hit-testing, the focus ring and D-pad
        navigation all come from the machinery already here. The only state that
        has to live on the runtime is the buffer itself. Focus starts on RUN, so
        a command needing no edit is still a single press away.

        The on-screen keyboard comes up only when there is no real one to type
        on. With a keyboard attached the command gets the whole body instead,
        wrapped over as many rows as fit; the ⌨ button summons the keys anyway.
        """
        from src.fb.editline import RUN_ID, LineEdit

        self.edit = EditSession(
            title=title,
            line=LineEdit(text),
            on_submit=on_submit,
            keys=not getattr(self.reader, "has_keyboard", False),
        )
        self._show_built(self._edit_screen())
        self._focus_region(RUN_ID)

    def _edit_screen(self) -> dict:
        """The editor screen for the open session (also the rebuild after a layer flip)."""
        assert self.edit is not None
        from src.fb.editline import build_editline

        return build_editline(self.edit.title, self.edit.line, self.edit.layer, keys=self.edit.keys)

    def _handle_edit(self, op: str) -> None:
        """An ``ed:`` action from a key tap (or the D-pad pressing one)."""
        session = self.edit
        if session is None:
            logger.info("edit op %s ignored — no open editor", op)
            return
        kind, _, arg = op.partition(":")
        line = session.line
        if kind == "ch":
            line.insert(arg)
        elif kind == "sp":
            line.insert(" ")
        elif kind == "bs":
            line.backspace()
        elif kind == "del":
            line.delete()
        elif kind == "left":
            line.move(-1)
        elif kind == "right":
            line.move(1)
        elif kind == "layer":
            from src.fb.editline import DEFAULT_LAYER

            # Pressing the live layer's own key returns to letters, so neither
            # toggle can strand the user on a layer with no way back.
            session.layer = DEFAULT_LAYER if session.layer == arg else arg
            self._reshow(self._edit_screen())  # new labels on every key: full repaint
            return
        elif kind == "keys":
            session.keys = not session.keys  # the field resizes: full repaint
            self._reshow(self._edit_screen())
            return
        elif kind == "run":
            self._submit_edit()
            return
        else:
            logger.info("unhandled edit op: %s", op)
            return
        self._refresh_edit_field()

    def _submit_edit(self) -> None:
        """Close the editor, restore what it opened over, and hand on the line.

        Backing out *first* means the terminal frames over the tool screen, so
        Back from a finished tool lands where the user started instead of on a
        dead editor whose session has already been spent.
        """
        session = self.edit
        if session is None:
            return
        self.edit = None
        text = session.line.text.strip()
        self.back()
        if text:  # an empty line has nothing to run — RUN just cancels
            session.on_submit(text)

    def _refresh_edit_field(self) -> None:
        """Repaint the command field's *changed rows* after a keystroke.

        Row-diffed rather than repainting the whole field: with the on-screen
        keyboard down the field owns most of the panel, and pushing all of that
        at a keyboard's autorepeat rate is the fbtft SPI flood that hangs this
        kernel. Typing at the end of a line touches exactly one 15px row; only a
        reflow past the caret touches more. Same discipline as the terminal's
        dirty-row pass, and :meth:`_blit_bands` keeps the writes full-width.

        The new text goes into ``source`` as well as the expanded ``screen``:
        :func:`expand` deep-copies, so any later full render (a screensaver wake,
        a theme change) rebuilds from ``source`` and would otherwise resurrect a
        stale line.
        """
        from src.fb import editline

        if self.edit is None or self.screen is None or self.source is None:
            return
        field = editline.field_metrics(self.edit.keys)
        lines, caret_x, caret_y = editline.field_view(self.edit.line, self.edit.keys)
        # The row the caret leaves needs repainting as much as the one it lands on.
        dirty = {self._caret_row(field), (caret_y - field.top) // editline.CELL_H}
        for index in range(field.rows):
            value = lines[index] if index < len(lines) else ""
            rid = editline.row_id(index)
            for screen in (self.source, self.screen):
                region = next((r for r in screen.regions if r.id == rid), None)
                if region is None or region.text is None:
                    continue
                if screen is self.screen and region.text["value"] != value:
                    dirty.add(index)
                region.text["value"] = value
        for screen in (self.source, self.screen):
            caret = next((r for r in screen.regions if r.id == editline.CARET_ID), None)
            if caret is not None and caret.rect is not None:
                caret.rect[0], caret.rect[1] = caret_x, caret_y
        boxes = []
        for index in sorted(dirty):
            if 0 <= index < field.rows:
                # Painting a row's box also repaints the caret overlapping it.
                box = self.comp.paint_region(self.screen, editline.row_id(index))
                if box is not None:
                    boxes.append(box)
        self._blit_bands(boxes)

    def _caret_row(self, field) -> int:  # noqa: ANN001 — editline.Field
        """Which field row the caret is painted on right now."""
        from src.fb import editline

        assert self.screen is not None
        caret = next((r for r in self.screen.regions if r.id == editline.CARET_ID), None)
        if caret is None or caret.rect is None:
            return 0
        return (caret.rect[1] - field.top) // editline.CELL_H

    def _focus_region(self, region_id: str) -> None:
        """Put the focus ring on *region_id* if it is focusable on this screen."""
        for index, region in enumerate(self.focusables):
            if region.id == region_id:
                self._set_focus(index)
                return

    # --- terminal -------------------------------------------------------------

    def _open_terminal(self, cat_id: str, tool_id: str) -> None:
        """Offer the tool's command for editing, then spawn what comes back.

        The catalogue's command is only ever a starting point — ``nmap`` with no
        target and ``tcpdump`` on the wrong interface are the reason this step
        exists — so ``run:`` opens the editor rather than a PTY. A line the user
        has run before is offered again in preference to the catalogue default.
        """
        if self.command_source is None:
            logger.info("run %s:%s ignored — no command_source wired", cat_id, tool_id)
            return
        info = self.command_source(cat_id, tool_id)
        if info is None:
            logger.info("run %s:%s ignored — unknown tool", cat_id, tool_id)
            return
        command, label = info
        key = f"{cat_id}:{tool_id}"
        self.open_editor(
            label,
            self._recall_command(key) or command,
            lambda text: self._run_edited(key, text, label),
        )

    def _run_edited(self, key: str, command: str, label: str) -> None:
        """Remember the edited line for next time, then run it."""
        if self.command_store is not None:
            self.command_store.remember(key, command)
        self._launch_terminal(command, label)

    def _recall_command(self, key: str) -> str | None:
        if self.command_store is None:
            return None
        try:
            return self.command_store.recall(key)
        except Exception:  # noqa: BLE001 — a bad history file must not block a run
            logger.warning("could not read the command history for %s", key, exc_info=True)
            return None

    def _launch_terminal(self, command: str, title: str) -> None:
        """Open the PTY terminal on *command*, framed over the current screen."""
        from src.fb.terminal import TerminalController

        self.terminal = TerminalController(self.comp, self.prefs)
        self.terminal.open(command, title=title)

    def _close_terminal(self) -> None:
        """Kill the running tool and repaint the screen it was launched from."""
        if self.terminal is None:
            return
        for job_id, controller in list(self.background.items()):
            if controller is self.terminal:  # a reattached job — forget it too
                del self.background[job_id]
        self.terminal.close()
        self.terminal = None
        self._render_page()

    def _background_terminal(self) -> None:
        """Detach the running tool: keep it pumping, give the panel back.

        The controller stays alive (PTY + emulator), so the tool keeps running
        and reattaching from the Jobs page shows its real current screen — that's
        how you read the output of a scan you walked away from. An
        already-finished tool has nothing to background; that's just a close.
        """
        if self.terminal is None:
            return
        if self.terminal.exited:
            self._close_terminal()
            return
        if self.terminal in self.background.values():  # already detached, just hide it
            self.terminal.visible = False
            self.terminal = None
            self._render_page()
            return
        if len(self.background) >= MAX_BACKGROUND:
            self.open_modal(
                Modal(
                    title="Jobs",
                    message=f"{MAX_BACKGROUND} background jobs already — close one first",
                    cancel_label=None,
                    confirm_label="OK",
                ),
                on_result=lambda _ok: None,
            )
            return
        self._next_job_id += 1
        self.terminal.visible = False
        self.background[self._next_job_id] = self.terminal
        self.terminal = None
        self._render_page()

    def _reattach(self, job_id: int) -> None:
        """Bring a backgrounded job back to the panel."""
        controller = self.background.get(job_id)
        if controller is None:
            return
        self.terminal = controller
        controller.redraw()

    def background_jobs(self) -> list[tuple[int, str, bool]]:
        """``(job_id, title, running)`` per detached terminal, oldest first.

        Keyed by a job id rather than the pid: a finished job stays listed so its
        output can still be read, and by then the kernel may have handed its pid
        to something else.
        """
        return [(jid, c.title, not c.exited) for jid, c in self.background.items()]

    def _pump_terminals(self) -> None:
        """Advance the on-panel terminal and every detached one — **once each**.

        A reattached job is both ``self.terminal`` and a ``background`` entry;
        pumping it twice a tick would double its blit rate, which is exactly the
        SPI flood that wedges fbtft. Only the visible one paints.
        """
        pumped: set[int] = set()
        if self.terminal is not None:
            self.terminal.pump()
            pumped.add(id(self.terminal))
        for controller in list(self.background.values()):
            if id(controller) not in pumped:
                controller.pump()

    def _handle_terminal(self, event: Event) -> None:
        """While a terminal is up: Back closes it, BG detaches it, keys go to the PTY.

        The one key the HMI keeps for itself is a **bare Esc** — with a keyboard
        attached there was otherwise no way out of the terminal at all (Back is
        touch, the controller's B button, or soft-key 0). A literal ESC for
        vim/less/htop is still one keystroke away as ``Ctrl+[``, which
        :func:`~src.fb.input.key_to_bytes` already renders as ``0x1b``; so does
        any ``Alt+<key>``, which prefixes ESC. Only the unmodified key is claimed.
        """
        assert self.terminal is not None
        if isinstance(event, TouchTap):
            if self.terminal.frame is None:
                return
            region = hit_test(self.terminal.frame, event.x, event.y)
            action = (region.touch or {}).get("action") if region is not None else None
            if action == "back":
                self._close_terminal()
            elif action == "term:bg":
                self._background_terminal()
        elif isinstance(event, Back):
            self._close_terminal()  # controller B / touch Back bar
        elif isinstance(event, Soft):
            # Soft 0 is Back everywhere; 1 detaches, matching the on-screen buttons.
            if event.index == 0:
                self._close_terminal()
            else:
                self._background_terminal()
        elif isinstance(event, Nav):
            # Joystick/arrows walk the scrollback. Left/right page, up/down step.
            if event.direction in ("up", "down"):
                self.terminal.scroll(-1 if event.direction == "up" else 1)
            else:
                self.terminal.scroll_page(-1 if event.direction == "left" else 1)
        elif isinstance(event, Scroll):
            self.terminal.scroll(-event.delta)  # wheel/encoder up = back in time
        elif isinstance(event, Select):
            self.terminal.to_live()
        elif isinstance(event, Key):
            if event.keysym == "backspace" and event.ctrl:
                self._close_terminal()  # reserved for the HMI (see the docstring)
            elif event.keysym in ("pageup", "pagedown") and event.shift:
                # Shift+PageUp/Down is the xterm scrollback convention precisely
                # because programs never see it. Bare PageUp/Down stays with the
                # child — less and vim need it — matching this handler's rule of
                # claiming as few keys as possible.
                self.terminal.scroll_page(-1 if event.keysym == "pageup" else 1)
            else:
                self.terminal.send(key_to_bytes(event))

    # --- touch calibration ----------------------------------------------------

    def _start_calibration(self) -> None:
        """Enter the calibration screen (four targets, then a verify pass)."""
        from src.fb.calibrate import Calibration

        self.calibration = Calibration(self.fb.width, self.fb.height)
        self._render_calibration()

    def _handle_calibration(self, event: Event) -> None:
        """Feed taps to the state machine; Back finishes or aborts."""
        from src.fb.calibrate import write_cal
        from src.fb.input import DEFAULT_CAL, load_cal

        cal_state = self.calibration
        assert cal_state is not None
        if isinstance(event, Back | Soft):
            if cal_state.verifying and cal_state.cal is not None:
                write_cal(cal_state.cal, DEFAULT_CAL)
                # Adopt it immediately: the next tap should use the new mapping,
                # not wait for a restart.
                self.reader.cal = load_cal(DEFAULT_CAL)
                logger.info("touch calibration saved: %s", cal_state.cal)
            self.calibration = None
            self._render_page()
            return
        if isinstance(event, TouchTap):
            if cal_state.verifying:
                # Show where the NEW calibration maps this tap. reader.cal is
                # still the old one, so map it here rather than trusting x/y.
                if event.raw is not None and cal_state.cal is not None:
                    from src.fb.input import raw_to_pixel

                    cal_state.dots.append(
                        raw_to_pixel(*event.raw, cal_state.cal, self.fb.width, self.fb.height)
                    )
            else:
                cal_state.feed(event.raw)
            self._render_calibration()

    def _render_calibration(self) -> None:
        """Paint the target (or the verify dots) straight onto the canvas.

        Direct drawing rather than regions: a crosshair and ring are not
        expressible as fills or text, and the terminal already sets the precedent
        for painting the canvas directly.
        """
        from src.fb.colors import resolve_color
        from src.fb.compositor import _load_font

        cal_state = self.calibration
        if cal_state is None:
            return
        canvas = self.comp.canvas
        w, h = self.fb.width, self.fb.height
        bg = resolve_color("bg")
        text = resolve_color("text")
        # Colour means "tap me"; grey would read as a dead screen.
        accent = resolve_color("accent")
        canvas.fill_rect(0, 0, w, h, bg)
        draw = canvas.draw
        font = _load_font(12)

        target = cal_state.target
        if target is not None:
            px, py = target
            draw.line((0, py, w, py), fill=accent, width=1)
            draw.line((px, 0, px, h), fill=accent, width=1)
            r = 16
            draw.ellipse((px - r, py - r, px + r, py + r), outline=accent, width=3)
            draw.ellipse((px - 3, py - 3, px + 3, py + 3), fill=accent)
        for dx, dy in cal_state.dots:
            draw.ellipse((dx - 5, dy - 5, dx + 5, dy + 5), fill=resolve_color("accent2"))

        label = cal_state.label
        bb = draw.textbbox((0, 0), label, font=font)
        tx = max(0, (w - (bb[2] - bb[0])) // 2)
        ty = h // 2 - 8 if (target is None or target[1] > h // 2) else h // 2 + 8
        draw.text((tx, ty), label, font=font, fill=text)
        self.fb.blit_full(canvas.to_rgb565())

    def _confirm_install(self, cat_id: str, tool_id: str) -> None:
        """Offer to install ONE tool, then run the install in the PTY terminal.

        Per-tool and on demand — there is deliberately no "install everything"
        button. It goes through the terminal rather than a silent subprocess so
        apt's output is visible, and scrollback makes a long run reviewable.
        """
        from src.services.tool_catalog import build_install_script, install_for
        from src.utils.paths import extract_executable

        if self.command_source is None:
            logger.info("get %s:%s ignored — no command_source wired", cat_id, tool_id)
            return
        found = self.command_source(cat_id, tool_id)
        if found is None:
            logger.info("get %s:%s ignored — unknown tool", cat_id, tool_id)
            return
        command, label = found
        binary = (extract_executable(command) or "").split("/")[-1]
        if not binary:
            logger.info("get %s:%s ignored — no binary to install", cat_id, tool_id)
            return
        install = install_for(binary)
        if install.kind == "manual":
            self.open_modal(
                Modal(title=label, message=install.spec, confirm_label="OK"),
                on_result=lambda _ok: None,
            )
            return
        self.open_modal(
            Modal(
                title=f"Install {binary}",
                message=f"Fetch {install.spec} via {install.kind}?",
                confirm_label="Install",
            ),
            on_result=lambda ok: (
                self._launch_terminal(build_install_script([install]), f"install {binary}")
                if ok
                else None
            ),
        )

    def _confirm_power(self, what: str) -> None:
        """Confirm a power action, then run it via the injected ``power_exec``."""
        label = "Power Off" if what == "poweroff" else what.capitalize()
        self.open_modal(
            Modal(title=label, message=f"{label} the deck now?", confirm_label=label),
            on_result=lambda ok: self._run_power(what) if ok else None,
        )

    def _run_power(self, what: str) -> None:
        if self.power_exec is None:
            logger.info("power %s ignored — no power_exec wired", what)
            return
        self.power_exec(what)

    _NET_LABELS = {"hotspot": "Hotspot", "share": "Share", "bridge": "Bridge", "stop": "Stop"}

    def _confirm_net(self, mode: str) -> None:
        """Confirm a net-mode switch (it can drop the link), then run it."""
        label = self._NET_LABELS.get(mode, mode.capitalize())
        msg = "Stop network mode?" if mode == "stop" else f"Switch to {label}? (may drop the link)"
        self.open_modal(
            Modal(title=label, message=msg, confirm_label=label),
            on_result=lambda ok: self._run_net(mode) if ok else None,
        )

    def _run_net(self, mode: str) -> None:
        if self.net_exec is None:
            logger.info("net %s ignored — no net_exec wired", mode)
            return
        self.net_exec(mode)

    # A CONTROLS toggle that can cut the link the deck is administered over gets
    # a confirm; Bluetooth and volume are a tap, because getting them back costs
    # nothing. Airplane names both radios — it is the one that strands a deck.
    _CTL_CONFIRM = {
        "wifi": ("Wi-Fi", "Toggle Wi-Fi? This can drop the deck's own link."),
        "airplane": ("Airplane", "Toggle airplane? Blocks Wi-Fi and Bluetooth."),
    }

    def _confirm_ctl(self, op: str) -> None:
        """Confirm the link-dropping toggles, then apply; the rest go straight through."""
        prompt = self._CTL_CONFIRM.get(op)
        if prompt is None:
            self._run_ctl(op)
            return
        label, message = prompt
        self.open_modal(
            Modal(title=label, message=message, confirm_label=label),
            on_result=lambda ok: self._run_ctl(op) if ok else None,
        )

    def _run_ctl(self, op: str) -> None:
        """Apply a toggle and repaint CONTROLS with the state it actually reached.

        The screen is rebuilt from a fresh read rather than from what was asked
        for, so a radio that refuses to come up shows as still off instead of
        lying. ``None`` back means the deck can't do it at all — say so, rather
        than leaving a tile that looks live and does nothing.
        """
        if self.ctl_action is None:
            logger.info("ctl %s ignored — no ctl_action wired", op)
            return
        screen = self.ctl_action(op)
        if screen is None:
            self.open_modal(
                Modal(
                    title="Unavailable",
                    message=f"{op} is not available on this deck.",
                    cancel_label=None,
                    confirm_label="OK",
                ),
                on_result=lambda _ok: None,
            )
            return
        self._reshow(screen)

    def _handle_bt(self, rest: str) -> None:
        """Bluetooth ops: ``pair:<mac>`` runs in the terminal; the rest refresh in place."""
        if rest.startswith("pair:"):
            mac = rest.split(":", 1)[1]
            if self.bt_pair_command is not None:
                self._launch_terminal(self.bt_pair_command(mac), f"pair {mac}")
            return
        if self.bt_action is None:
            logger.info("bt %s ignored — no bt_action wired", rest)
            return
        screen = self.bt_action(rest)
        if screen is not None:
            self._reshow(screen)

    # --- jobs -----------------------------------------------------------------

    def _jobs_screen(self) -> dict:
        """Build the Jobs page. **The runtime owns it** — it owns live terminals.

        The page merges the process-wide detached-job registry with this
        runtime's backgrounded terminals, which only it can see; so both showing
        the page and acting on a row go through here rather than through
        ``settings_action`` like every other settings page.
        """
        from src.fb.settings_panels import jobs_screen

        return jobs_screen(self.background_jobs())

    def _handle_jobs(self, op: str) -> None:
        """``open:<job>`` reattaches a detached terminal; ``kill:<pid>`` ends a
        registry job.

        Only registry jobs are killed from here — a detached terminal is killed
        by reattaching and pressing Back, so you always see what you're ending.
        """
        action, _, arg = op.partition(":")
        number = int(arg) if arg.isdigit() else None
        if action == "open" and number is not None:
            self._reattach(number)
            return
        if action == "kill" and number is not None:
            from src.services.jobs import registry

            registry.kill(number)
        elif action != "refresh":
            logger.info("unhandled jobs op: %s", op)
            return
        self._reshow(self._jobs_screen())

    def _handle_set(self, rest: str) -> None:
        """A settings edit (``set:<page>:<op>``): apply it, repaint the page.

        Ops that need a real terminal (tailscale auth) are claimed first by
        ``settings_command``; the rest mutate a store and hand back the rebuilt
        page. A theme op rewrites ``fb-colors.json``, so the palette is re-read
        before the repaint — the new colours land on the same frame. Jobs ops go
        to :meth:`_handle_jobs`, which can see this runtime's own terminals.
        """
        if rest.startswith("jobs:"):
            self._handle_jobs(rest.split(":", 1)[1])
            return
        if self.settings_command is not None:
            command = self.settings_command(rest)
            if command is not None:
                self._launch_terminal(*command)
                return
        if self.settings_action is None:
            logger.info("set %s ignored — no settings_action wired", rest)
            return
        screen = self.settings_action(rest)
        if screen is None:
            logger.info("unhandled setting: %s", rest)
            return
        if rest.startswith("theme:"):
            self.reload_colors()
        self._reshow(screen)

    def reload_colors(self) -> None:
        """Re-read ``fb-colors.json`` so a theme change applies to the live HMI."""
        self.prefs = ColorStore().load()
        self.comp.prefs = self.prefs

    # --- screensaver ----------------------------------------------------------

    def _idle_check(self, now: float) -> None:
        """Trip the screensaver once input has been quiet for long enough.

        Not while a modal is up: that dialog is waiting on an answer, and
        painting rain over it would strand the confirmation off-screen.
        """
        saver = self.saver
        if saver is None or saver.active or not saver.enabled or self.modal is not None:
            return
        if now - self._activity < saver.idle_seconds:
            return
        if self.terminal is not None:
            # Keep draining its PTY (a chatty tool would otherwise block on a
            # full pipe) but stop it painting — the rain owns the panel now.
            self.terminal.visible = False
        saver.start(now)

    def _wake(self) -> None:
        """Dismiss the screensaver and repaint whatever it covered."""
        if self.saver is None:
            return
        self.saver.stop()
        if self.terminal is not None:
            self.terminal.redraw()
        elif self.screen is not None:
            self._render_page()
            if self.modal is not None:
                self.comp.render_overlay(self.modal.regions, modal_box())

    # --- input ------------------------------------------------------------------

    def handle(self, event: Event) -> None:
        self._activity = self._now()
        if self.saver is not None and self.saver.active:
            self._wake()  # the event that wakes the panel is consumed, not acted on
            return
        if self.calibration is not None:
            self._handle_calibration(event)
            return
        if self.terminal is not None:
            self._handle_terminal(event)
            return
        if self.screen is None:
            return
        if self.modal is not None:
            self._handle_modal(event)
            return
        if isinstance(event, TouchTap):
            region = hit_test(self.screen, event.x, event.y)
            if region is not None:
                self.dispatch(region.touch["action"])  # type: ignore[index]  # hit_test checked
        elif isinstance(event, Nav):
            self._move_focus_dir(event.direction)
        elif isinstance(event, Scroll):
            self._move_focus(-1 if event.delta > 0 else 1)  # wheel up = previous
        elif isinstance(event, Select):
            self._activate_focused()
        elif isinstance(event, Back):
            self.back()
        elif isinstance(event, Soft):
            self._handle_soft(event.index)
        elif isinstance(event, Key):
            self._handle_menu_key(event)

    def _handle_soft(self, index: int) -> None:
        """Context soft-keys under the screen. Soft 0 = Back; 1-3 are per-screen.

        The others dispatch ``soft:<i>`` so a screen (via ``on_action``) can bind
        context actions later; unbound, they no-op instead of crashing.
        """
        if index == 0:
            self.back()
        else:
            self.dispatch(f"soft:{index}")

    def _handle_menu_key(self, key: Key) -> None:
        """A typing keyboard driving the menus: arrows move, Enter/Esc act."""
        if self.edit is not None and self._edit_key(key):
            return
        if key.keysym in ("up", "down", "left", "right"):
            self._move_focus_dir(key.keysym)
        elif key.keysym == "enter":
            self._activate_focused()
        elif key.keysym == "esc":
            self.back()

    _EDIT_KEYS = {
        "backspace": lambda line: line.backspace(),
        "delete": lambda line: line.delete(),
        "left": lambda line: line.move(-1),
        "right": lambda line: line.move(1),
        "home": lambda line: line.home(),
        "end": lambda line: line.end(),
    }

    def _edit_key(self, key: Key) -> bool:
        """Type *key* into the open line edit; False if the editor doesn't want it.

        A real keyboard edits text directly, so **left/right move the caret** here
        rather than the focus ring — someone typing a command wants the cursor,
        and the joystick still drives the on-screen keys through :class:`Nav`,
        which this never sees. Up/down and Esc fall through untouched, so the
        keyboard can still reach the keys and back out.
        """
        assert self.edit is not None
        if key.ctrl or key.alt:
            return False
        line = self.edit.line
        action = self._EDIT_KEYS.get(key.keysym)
        if action is not None:
            action(line)
        elif key.keysym == "enter":
            self._submit_edit()
            return True  # the editor is gone; nothing left to repaint
        elif key.text and key.text.isprintable():
            line.insert(key.text)
        else:
            return False
        self._refresh_edit_field()
        return True

    def _activate_focused(self) -> None:
        if self.focus is not None:
            self.dispatch(self.focusables[self.focus].touch["action"])  # type: ignore[index]

    def _move_focus(self, delta: int) -> None:
        """Linear focus step (encoder/wheel): wraps around the focusable list."""
        if not self.focusables:
            return
        if self.focus is None:
            self._set_focus(0 if delta > 0 else len(self.focusables) - 1)
        else:
            self._set_focus((self.focus + delta) % len(self.focusables))

    def _move_focus_dir(self, direction: str) -> None:
        """Spatial 2D focus move (joystick/arrows): the nearest tile that way.

        From nothing focused, down/right enters at the first tile and up/left at
        the last. Otherwise pick the focusable whose centre lies in *direction*,
        preferring ones aligned on the perpendicular axis and nearest; no move
        when there's nothing that way (grids don't wrap under directional nav).
        """
        if not self.focusables:
            return
        if self.focus is None:
            self._set_focus(0 if direction in ("down", "right") else len(self.focusables) - 1)
            return
        cur = self.focusables[self.focus].rect  # type: ignore[assignment]
        cx, cy = cur[0] + cur[2] / 2, cur[1] + cur[3] / 2  # type: ignore[index]
        best: int | None = None
        best_score: float | None = None
        for i, region in enumerate(self.focusables):
            if i == self.focus:
                continue
            rx, ry, rw, rh = region.rect  # type: ignore[misc]
            dx, dy = (rx + rw / 2) - cx, (ry + rh / 2) - cy
            if direction == "up" and dy < -1:
                primary, secondary = -dy, abs(dx)
            elif direction == "down" and dy > 1:
                primary, secondary = dy, abs(dx)
            elif direction == "left" and dx < -1:
                primary, secondary = -dx, abs(dy)
            elif direction == "right" and dx > 1:
                primary, secondary = dx, abs(dy)
            else:
                continue
            score = secondary * 2 + primary  # aligned + near wins
            if best_score is None or score < best_score:
                best, best_score = i, score
        if best is not None:
            self._set_focus(best)

    def _set_focus(self, index: int) -> None:
        """Update the logical focus index; the panel catches up in :meth:`_refresh_focus`.

        Rendering is deliberately decoupled from input: a held arrow / joystick
        fires focus moves far faster than the SPI panel can flush, so painting on
        every event floods the fbtft path and wedges the kernel — even with a
        single full-width blit per move. We only move the index here and let the
        loop repaint at a bounded rate, coalescing bursts.
        """
        self.focus = index
        self._nav_at = self._now()
        self._refresh_focus()

    def _refresh_focus(self, now: float | None = None) -> None:
        """Repaint the focus ring if it moved and motion has settled (debounced).

        Repaints when nav has been idle for ``FOCUS_SETTLE`` (the burst ended, or
        it was a single press) or after ``FOCUS_MAX_INTERVAL`` since the last
        paint (a heartbeat so a continuous hold still advances). The run loop
        calls this each tick so deferred moves flush without new input.
        """
        if self.screen is None or self.modal is not None or self.terminal is not None:
            return
        if self.saver is not None and self.saver.active:
            return  # the rain owns the panel
        if self.focus == self._shown_focus:
            return
        now = self._now() if now is None else now
        settled = now - self._nav_at >= FOCUS_SETTLE
        heartbeat = now - self._last_focus_blit >= FOCUS_MAX_INTERVAL
        if not (settled or heartbeat):
            return  # mid-burst — wait for it to settle (or the heartbeat)
        boxes: list[tuple[int, int, int, int]] = []
        shown = self._shown_focus
        if shown is not None and shown != self.focus and shown < len(self.focusables):
            box = self.comp.paint_region(self.screen, self.focusables[shown].id)  # clear old ring
            if box is not None:
                boxes.append(box)
        if self.focus is not None:
            boxes.append(self._paint_focused(self.focusables[self.focus]))
        self._blit_bands(boxes)
        self._shown_focus = self.focus
        self._last_focus_blit = now

    def _paint_focused(self, region: RegionDef) -> tuple[int, int, int, int]:
        """Paint *region* + its focus ring into the canvas; return its box."""
        assert self.screen is not None
        box = self.comp.paint_region(self.screen, region.id)
        x, y, w, h = region.rect  # type: ignore[misc]  # resolved by the loader
        color = resolve_color(FOCUS_COLOR, self.prefs)
        canvas, t = self.comp.canvas, FOCUS_THICKNESS
        canvas.fill_rect(x, y, w, t, color)
        canvas.fill_rect(x, y + h - t, w, t, color)
        canvas.fill_rect(x, y, t, h, color)
        canvas.fill_rect(x + w - t, y, t, h, color)
        return box if box is not None else (x, y, x + w, y + h)

    def _blit_bands(self, boxes: list[tuple[int, int, int, int]]) -> None:
        """Push each box as its own full-width, stride-aligned blit.

        Full-width so ``blit_rect`` takes the single-``pwrite`` path (partial
        width writes per scanline and floods the fbtft SPI path). Per-box rather
        than one min→max span so a move between distant tiles doesn't blit the
        whole body — only the two tile-tall bands actually change.
        """
        for _left, top, _right, bot in boxes:
            data = self.comp.canvas.to_rgb565((0, top, layout.PANEL_W, bot))
            self.fb.blit_rect(0, top, layout.PANEL_W, bot - top, data)

    # --- the loop -----------------------------------------------------------------

    RESCAN_INTERVAL = 3.0  # seconds between input-device hotplug rescans

    def run(self) -> None:
        """Poll → dispatch → flush focus → tick → rescan → unblank, until stopped."""
        self.running = True
        now = self._now()
        next_rescan = now + self.RESCAN_INTERVAL
        next_unblank = now
        rescan = getattr(self.reader, "rescan", None)
        while self.running:
            for event in self.reader.poll(timeout=TICK):
                self.handle(event)
            now = self._now()
            self._pump_terminals()  # on-panel + detached tools keep advancing
            saving = self.saver is not None and self.saver.active
            if saving:
                self.saver.tick(now)  # type: ignore[union-attr]  # saving implies not None
            else:
                self._refresh_focus()  # flush any focus move the debounce deferred
                if self.terminal is None:
                    self.tick()
                self._idle_check(now)
            if rescan is not None and now >= next_rescan:
                rescan()  # pick up a freshly-paired BT keyboard/mouse
                next_rescan = now + self.RESCAN_INTERVAL
            # Keep the panel awake — but don't poke fbtft every tick, and leave it
            # to the screensaver while that owns the frame.
            if not saving and now >= next_unblank:
                self.fb.unblank()
                next_unblank = now + UNBLANK_INTERVAL


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="CyberDeck fb HMI runtime")
    parser.add_argument("--screen", default="screens/menu.yaml", help="entry screen YAML")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    from src.fb.framebuffer import FrameBuffer  # fbdev only exists on the deck

    entry = Path(args.screen)
    fb = FrameBuffer()
    reader = InputReader.open(size=(fb.width, fb.height))
    logger.info(
        "fb %dx%d, touch=%s buttons=%s", fb.width, fb.height, reader.has_touch, reader.has_buttons
    )
    # Pull numpy in behind the UI rather than ahead of it. Canvas packs RGB565 in
    # pure Python until this lands (~31 fps on the deck, faster than the panel),
    # so nothing waits on a ~0.8s cold import that boot I/O contention inflates
    # roughly 17x. See src/fb/canvas.py.
    start_numpy_preload()
    from src.fb.bluetooth_panel import bt_action, bt_pair_command
    from src.fb.catalog import category_screen, tool_command, tool_screen
    from src.fb.deck_actions import net_exec, power_exec
    from src.fb.panels import ctl_action, screen_source
    from src.fb.providers import default_providers
    from src.fb.screensaver import Screensaver, play_boot_splash
    from src.fb.settings_panels import set_action, set_command
    from src.services.backlight import discover
    from src.services.command_history import CommandHistoryStore
    from src.services.prefs import PrefsStore

    prefs = PrefsStore().load()
    saver_cfg = prefs.screensaver
    runtime = Runtime(
        fb,
        reader,
        screens_dir=entry.parent,
        prefs=ColorStore().load(),
        providers=default_providers(),
        category_source=category_screen,
        tool_source=tool_screen,
        screen_source=screen_source,
        command_source=tool_command,
        power_exec=power_exec,
        net_exec=net_exec,
        ctl_action=ctl_action,
        bt_action=bt_action,
        bt_pair_command=bt_pair_command,
        settings_action=set_action,
        settings_command=set_command,
        screensaver=Screensaver(fb, saver_cfg, backlight=discover()),
        command_store=CommandHistoryStore(),
    )
    # The status-bar jobs count spans both sources: detached terminals (which
    # only this runtime can see) and the process-wide detached-job registry.
    base_jobs = runtime.providers["jobs"]
    runtime.providers["jobs"] = lambda: _jobs_count(runtime, base_jobs)
    logger.info("screensaver: mode=%s idle=%ss", saver_cfg.mode, saver_cfg.idle_seconds)
    # The splash goes here rather than earlier so the rain runs out onto the menu
    # with no black frame between them: everything above is already built, and
    # `show` is the next thing that paints.
    boot_cfg = prefs.boot_splash
    if boot_cfg.enabled:
        logger.info("boot splash: mode=%s %ss", boot_cfg.mode, boot_cfg.seconds)
        play_boot_splash(fb, boot_cfg, reader=reader)
    runtime.show(entry, push=False)
    # First run on an uncalibrated deck: go straight into calibration rather than
    # handing the user a panel whose taps land in the wrong place. This is the
    # ONLY first-run path — there is no separate calibration service and no second
    # implementation to drift from this one. The HMI installs, starts, and
    # calibrates itself.
    if not os.path.exists(DEFAULT_CAL):
        logger.info("no touch calibration at %s — starting first-run calibration", DEFAULT_CAL)
        runtime._start_calibration()
    try:
        runtime.run()
    except KeyboardInterrupt:
        pass
    finally:
        for controller in runtime.background.values():
            controller.close()
        if runtime.terminal is not None:
            runtime.terminal.close()
        reader.close()
        fb.close()


def _jobs_count(runtime: Runtime, base: Provider) -> str:
    """Detached terminals + registry jobs, as the status-bar text (blank if none)."""
    total = len(runtime.background)
    registry_count = _safe_provider(base)
    if registry_count.isdigit():
        total += int(registry_count)
    return str(total) if total else ""


if __name__ == "__main__":
    main()
