# CyberDeck framebuffer HMI — runtime loop

"""Drive the HMI: load a screen, render it, dispatch input, keep the glass lit.

The loop is deliberately tiny: ``poll`` the :class:`~src.fb.input.InputReader`
(with a short timeout so every tick also calls ``fb.unblank()`` — the console
blank timer powers the fbtft panel down otherwise), then dispatch:

- :class:`~src.fb.input.TouchTap` — :func:`~src.fb.input.hit_test` the current
  screen and fire the region's ``touch.action``.
- :class:`~src.fb.input.ButtonPress` — ``up``/``down`` cycle focus through the
  touch-actionable regions (top-to-bottom, left-to-right; a focus ring is drawn
  over the region), ``enter`` fires the focused action, ``esc`` navigates back.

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
from pathlib import Path

from src.fb.colors import ColorStore, resolve_color
from src.fb.compositor import Compositor
from src.fb.input import ButtonPress, Event, InputReader, TouchTap, hit_test
from src.fb.loader import load_screen
from src.fb.models import RegionDef, ScreenDef

logger = logging.getLogger(__name__)

TICK = 0.05  # poll timeout; also the unblank cadence (blank timer is minutes)
FOCUS_COLOR = "accent2"
FOCUS_THICKNESS = 3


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
    ) -> None:
        self.fb = fb
        self.reader = reader
        self.screens_dir = Path(screens_dir)
        self.prefs = prefs
        self.comp = (
            Compositor(fb, prefs) if assets_dir is None else Compositor(fb, prefs, assets_dir)
        )
        self.on_action = on_action
        self.screen: ScreenDef | None = None
        self.screen_path: Path | None = None
        self.history: list[Path] = []
        self.focusables: list[RegionDef] = []
        self.focus: int | None = None
        self.running = False

    # --- navigation -----------------------------------------------------------

    def show(self, path: str | Path, *, push: bool = True) -> None:
        """Load, render and make *path* the current screen."""
        path = Path(path)
        screen = load_screen(path)
        if push and self.screen_path is not None:
            self.history.append(self.screen_path)
        self.screen = screen
        self.screen_path = path
        self.focusables = sorted(
            (r for r in screen.regions if r.touch is not None),
            key=lambda r: (r.rect[1], r.rect[0]),  # type: ignore[index]  # resolved
        )
        self.focus = None
        self.comp.render(screen)

    def back(self) -> None:
        """Return to the previous screen (no-op at the root)."""
        if self.history:
            self.show(self.history.pop(), push=False)

    def dispatch(self, action: str) -> None:
        """``screen:<name>`` navigates; anything else goes to ``on_action``."""
        if action.startswith("screen:"):
            name = action.split(":", 1)[1]
            self.show(self.screens_dir / f"{name}.yaml")
        elif self.on_action is not None:
            self.on_action(action)
        else:
            logger.info("unhandled action: %s", action)

    # --- input ------------------------------------------------------------------

    def handle(self, event: Event) -> None:
        if self.screen is None:
            return
        if isinstance(event, TouchTap):
            region = hit_test(self.screen, event.x, event.y)
            if region is not None:
                self.dispatch(region.touch["action"])  # type: ignore[index]  # hit_test checked
        elif isinstance(event, ButtonPress):
            if event.key == "up":
                self._move_focus(-1)
            elif event.key == "down":
                self._move_focus(1)
            elif event.key == "enter":
                if self.focus is not None:
                    self.dispatch(self.focusables[self.focus].touch["action"])  # type: ignore[index]
            elif event.key == "esc":
                self.back()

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
        """Poll → dispatch → unblank, until ``running`` is cleared."""
        self.running = True
        while self.running:
            for event in self.reader.poll(timeout=TICK):
                self.handle(event)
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
    runtime = Runtime(fb, reader, screens_dir=entry.parent, prefs=ColorStore().load())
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
