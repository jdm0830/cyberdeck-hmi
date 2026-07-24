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

Actions: ``screen:<name>`` loads ``<screens_dir>/<name>.yaml`` (the previous
screen goes on a history stack for ``esc``); anything else is handed to the
``on_action`` callback so the service layer stays pluggable.

Entrypoint (deck)::

    python -m src.fb.runtime --screen screens/menu.yaml
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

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

logger = logging.getLogger(__name__)

TICK = 0.05  # poll timeout; also the unblank cadence (blank timer is minutes)
FOCUS_COLOR = "accent2"
FOCUS_THICKNESS = 3
ANIM_FPS = 1.5  # icon animation frame rate (gentle broadcast pulse)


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
        self.terminal = None  # active TerminalController while a tool is running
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
        self.focus: int | None = None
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

    def _enter(self, source: ScreenDef, *, loc: Path | ScreenDef, push: bool) -> None:
        """Make *source* current; remember *loc* so Back can restore it.

        A location is either a file ``Path`` (reloaded on Back) or an already
        resolved ``ScreenDef`` (a built screen, re-rendered as-is). This is the
        one place the current screen and history are updated.
        """
        if push and self._loc is not None:
            self.history.append(self._loc)
        self.source = source
        self._loc = loc
        self.screen_path = loc if isinstance(loc, Path) else None
        self.page = 0
        self.pages = page_count(source)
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
        self._bind_live()  # resolve {clock}/{net}/... into the frame before painting
        self.comp.render(self.screen)

    _SB_KEYS = ("netstate", "batt", "clipcount", "jobs", "clock")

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
        if action.startswith("screen:"):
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
        from src.fb.terminal import TerminalController

        self.terminal = TerminalController(self.comp, self.prefs)
        self.terminal.open(command, title=label)

    def _close_terminal(self) -> None:
        """Kill the running tool and repaint the screen it was launched from."""
        if self.terminal is None:
            return
        self.terminal.close()
        self.terminal = None
        self._render_page()

    def _handle_terminal(self, event: Event) -> None:
        """While a terminal is up: Back closes it; keys go to the PTY."""
        assert self.terminal is not None
        if isinstance(event, TouchTap):
            if self.terminal.frame is None:
                return
            region = hit_test(self.terminal.frame, event.x, event.y)
            if region is not None and (region.touch or {}).get("action") == "back":
                self._close_terminal()
        elif isinstance(event, Back):
            self._close_terminal()  # controller B / touch Back bar — NOT keyboard Esc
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

    # --- input ------------------------------------------------------------------

    def handle(self, event: Event) -> None:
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
            self._move_focus(-1 if event.direction in ("up", "left") else 1)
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
        if key.keysym in ("up", "left"):
            self._move_focus(-1)
        elif key.keysym in ("down", "right"):
            self._move_focus(1)
        elif key.keysym == "enter":
            self._activate_focused()
        elif key.keysym == "esc":
            self.back()

    def _activate_focused(self) -> None:
        if self.focus is not None:
            self.dispatch(self.focusables[self.focus].touch["action"])  # type: ignore[index]

    def _move_focus(self, delta: int) -> None:
        if not self.focusables:
            return
        old = self.focus
        if old is None:
            self.focus = 0 if delta > 0 else len(self.focusables) - 1
        else:
            self.focus = (old + delta) % len(self.focusables)
        if old is not None and old != self.focus:
            self._repaint(self.focusables[old], focused=False)
        self._repaint(self.focusables[self.focus], focused=True)

    def _repaint(self, region: RegionDef, *, focused: bool) -> None:
        """Repaint one region, optionally with the focus ring, and blit its box."""
        assert self.screen is not None
        self.comp.render_region(self.screen, region.id)
        if not focused:
            return
        x, y, w, h = region.rect  # type: ignore[misc]  # resolved by the loader
        color = resolve_color(FOCUS_COLOR, self.prefs)
        canvas, t = self.comp.canvas, FOCUS_THICKNESS
        canvas.fill_rect(x, y, w, t, color)
        canvas.fill_rect(x, y + h - t, w, t, color)
        canvas.fill_rect(x, y, t, h, color)
        canvas.fill_rect(x + w - t, y, t, h, color)
        self.fb.blit_rect(x, y, w, h, canvas.to_rgb565((x, y, x + w, y + h)))

    # --- the loop -----------------------------------------------------------------

    def run(self) -> None:
        """Poll → dispatch → refresh live bindings → unblank, until stopped."""
        self.running = True
        while self.running:
            for event in self.reader.poll(timeout=TICK):
                self.handle(event)
            if self.terminal is not None:
                self.terminal.pump()
            else:
                self.tick()
            self.fb.unblank()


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
    from src.fb.catalog import category_screen, tool_command, tool_screen
    from src.fb.deck_actions import net_exec, power_exec
    from src.fb.panels import screen_source
    from src.fb.providers import default_providers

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
    )
    runtime.show(entry, push=False)
    try:
        runtime.run()
    except KeyboardInterrupt:
        pass
    finally:
        reader.close()
        fb.close()


if __name__ == "__main__":
    main()
