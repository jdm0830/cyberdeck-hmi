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
place; anything else is handed to the ``on_action`` callback so the service
layer stays pluggable.

Entrypoint (deck)::

    python -m src.fb.runtime --screen screens/menu.yaml
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from src.fb import layout
from src.fb.bindings import Provider, binding_keys, render_template
from src.fb.colors import ColorStore, resolve_color
from src.fb.compositor import Compositor
from src.fb.input import (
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
        bt_action: Callable[[str], dict | None] | None = None,
        bt_pair_command: Callable[[str], str] | None = None,
        settings_action: Callable[[str], dict | None] | None = None,
        settings_command: Callable[[str], tuple[str, str] | None] | None = None,
        screensaver: Screensaver | None = None,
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
        self.bt_action = bt_action
        self.bt_pair_command = bt_pair_command
        self.settings_action = settings_action
        self.settings_command = settings_command
        self.saver = screensaver
        self.terminal = None  # active TerminalController while a tool is running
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
        self.focus: int | None = None  # logical focus (updated instantly by input)
        self._shown_focus: int | None = None  # focus currently painted on the panel
        self._last_focus_blit = 0.0  # monotonic time of the last focus repaint
        self._nav_at = 0.0  # monotonic time of the last nav event (debounce)
        self.modal: ScreenDef | None = None  # resolved overlay while a dialog is open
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
        for spec in layout.build_statusbar(values):
            self.screen.regions.append(RegionDef.model_validate(spec))

    def _bind_live(self) -> None:
        """Find live text regions, resolve them once, and arm their refreshes.

        Runs after :func:`expand` (so ``{page}`` is already gone) and before the
        full render, so the first frame already shows real values — no literal
        ``{clock}`` flash. Regions with a ``refresh`` keep updating; those with a
        binding but no ``refresh`` are resolved once here and never again.
        """
        assert self.screen is not None
        now = self._now()
        self.live = []
        self.anim = []
        if self.providers:
            for region in self.screen.regions:
                # Icons carry a {netstate}-style state binding; resolve it once at
                # build time (rare-changing; every navigation rebuilds).
                if region.icon is not None:
                    state = region.icon.get("state")
                    if isinstance(state, str) and binding_keys(state, self.providers):
                        region.icon["state"] = render_template(state, self.providers)
                    continue
                if region.text is None:
                    continue
                template = region.text.get("value", "")
                if not isinstance(template, str) or not binding_keys(template, self.providers):
                    continue
                value = render_template(template, self.providers)
                region.text["value"] = value
                self.live.append(
                    _Live(region, template=template, interval=region.refresh, last=value, due=now)
                )
        # Animate only icons that are actually "live" — a disconnected (grey)
        # RSS icon holds still; a connected one broadcasts.
        self.anim = [
            r
            for r in self.screen.regions
            if r.icon is not None
            and int(r.icon.get("frames", 1)) > 1
            and r.icon.get("state", "on") in ("on", "eth")
        ]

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
        """Advance animations + re-evaluate due live regions; blit only changes."""
        if self.modal is not None or self.screen is None:
            return  # freeze while a dialog owns the screen
        now = self._now() if now is None else now
        for region in self.anim:
            frames = int(region.icon.get("frames", 1))  # type: ignore[union-attr]
            frame = int(now * ANIM_FPS) % frames
            if region.icon.get("frame") != frame:  # type: ignore[union-attr]
                region.icon["frame"] = frame  # type: ignore[index]
                self.comp.render_region(self.screen, region.id)
        for live in self.live:
            if live.interval is None or now < live.due:
                continue
            live.due = now + live.interval
            value = render_template(live.template, self.providers)
            if value == live.last:
                continue
            live.last = value
            live.region.text["value"] = value  # type: ignore[index]  # text is not None
            self.comp.render_region(self.screen, live.region.id)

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
        elif action.startswith("pow:"):
            self._confirm_power(action.split(":", 1)[1])
        elif action.startswith("net:"):
            self._confirm_net(action.split(":", 1)[1])
        elif action.startswith("bt:"):
            self._handle_bt(action.split(":", 1)[1])
        elif action.startswith("set:"):
            self._handle_set(action.split(":", 1)[1])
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

    # --- terminal -------------------------------------------------------------

    def _open_terminal(self, cat_id: str, tool_id: str) -> None:
        """Spawn a tool in the PTY-backed terminal, framed over the current screen."""
        if self.command_source is None:
            logger.info("run %s:%s ignored — no command_source wired", cat_id, tool_id)
            return
        info = self.command_source(cat_id, tool_id)
        if info is None:
            logger.info("run %s:%s ignored — unknown tool", cat_id, tool_id)
            return
        command, label = info
        self._launch_terminal(command, label)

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
        """While a terminal is up: Back closes it, BG detaches it, keys go to the PTY."""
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
            self._close_terminal()  # controller B / touch Back bar — NOT keyboard Esc
        elif isinstance(event, Soft):
            # Soft 0 is Back everywhere; 1 detaches, matching the on-screen buttons.
            if event.index == 0:
                self._close_terminal()
            else:
                self._background_terminal()
        elif isinstance(event, Key):
            self.terminal.send(key_to_bytes(event))  # everything (incl. Esc) → PTY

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
        if key.keysym in ("up", "down", "left", "right"):
            self._move_focus_dir(key.keysym)
        elif key.keysym == "enter":
            self._activate_focused()
        elif key.keysym == "esc":
            self.back()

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
    from src.fb.bluetooth_panel import bt_action, bt_pair_command
    from src.fb.catalog import category_screen, tool_command, tool_screen
    from src.fb.deck_actions import net_exec, power_exec
    from src.fb.panels import screen_source
    from src.fb.providers import default_providers
    from src.fb.screensaver import Screensaver
    from src.fb.settings_panels import set_action, set_command
    from src.services.backlight import discover
    from src.services.prefs import PrefsStore

    saver_cfg = PrefsStore().load().screensaver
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
        bt_action=bt_action,
        bt_pair_command=bt_pair_command,
        settings_action=set_action,
        settings_command=set_command,
        screensaver=Screensaver(fb, saver_cfg, backlight=discover()),
    )
    # The status-bar jobs count spans both sources: detached terminals (which
    # only this runtime can see) and the process-wide detached-job registry.
    base_jobs = runtime.providers["jobs"]
    runtime.providers["jobs"] = lambda: _jobs_count(runtime, base_jobs)
    logger.info("screensaver: mode=%s idle=%ss", saver_cfg.mode, saver_cfg.idle_seconds)
    runtime.show(entry, push=False)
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
