# CyberDeckOS — Screensaver

"""Full-screen idle screensaver.

Renders an animated "matrix rain" of glyphs (or a pulsing DEFCON skull, if the
asset is present and ``mode="skull"``) on a black background. Dismisses on ANY
key press or mouse click by popping itself off the screen stack.

The animation runs on :meth:`set_interval` and is stopped in
:meth:`on_unmount`. The screen is fully testable in isolation: mount it, advance
a tick, press a key, and it pops.

Idle integration lives in :mod:`..services.idle_watcher` — the app pushes this
screen after N idle seconds and dims the backlight; see that module and this
screen's integration notes.
"""

from __future__ import annotations

import random
from pathlib import Path

from textual.app import ComposeResult
from textual.events import Click, Key, MouseDown
from textual.geometry import Size
from textual.widget import Widget

from ._base import DeckScreen

# Glyph palette for the rain. HALF-WIDTH katakana (U+FF6x–FF9x) + symbols: every
# glyph must be a single terminal cell. Full-width katakana (ア, カ, …) are two
# cells wide, so a row of `cols` of them overruns the panel width and wraps —
# the artefacts that were bleeding out of the bottom-right corner.
_GLYPHS = "01<>[]{}/\\|=+*#%$@!?ABCDEF0123456789ｱｶｻﾀﾅﾊﾏﾔﾗﾜｲｷｼﾁﾆﾋﾐﾘﾝｦｸｹｺﾂﾃﾄ"

# Where the optional skull art lives (assets/defcon_skull.txt at the repo root).
_ASSET_DIR = Path(__file__).resolve().parents[2] / "assets"
_SKULL_FILE = _ASSET_DIR / "defcon_skull.txt"


def load_skull() -> str | None:
    """Return the DEFCON skull art, or ``None`` if the asset is missing."""
    try:
        text = _SKULL_FILE.read_text(encoding="utf-8")
    except OSError:
        return None
    return text if text.strip() else None


class MatrixRain(Widget):
    """A digital-rain field. Stateless of Textual timers — call :meth:`step`."""

    DEFAULT_CSS = """
    MatrixRain {
        width: 100%;
        height: 100%;
        background: black;
        color: $success;
    }
    """

    def __init__(self, *, rng: random.Random | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        self._rng = rng or random.Random()
        self._cols = 0
        self._rows = 0
        # Per-column head position (the bright leading glyph) and trail length.
        self._heads: list[float] = []
        self._speeds: list[float] = []
        self._lengths: list[int] = []
        self._grid: list[list[str]] = []

    def _resize(self, width: int, height: int) -> None:
        if width == self._cols and height == self._rows:
            return
        self._cols = max(1, width)
        self._rows = max(1, height)
        r = self._rng
        self._heads = [r.uniform(-self._rows, 0) for _ in range(self._cols)]
        self._speeds = [r.uniform(0.4, 1.2) for _ in range(self._cols)]
        self._lengths = [r.randint(4, max(5, self._rows // 2)) for _ in range(self._cols)]
        self._grid = [[" "] * self._cols for _ in range(self._rows)]

    def step(self, width: int | None = None, height: int | None = None) -> None:
        """Advance the simulation one frame (then refresh)."""
        w = width if width is not None else self.size.width
        h = height if height is not None else self.size.height
        self._resize(w, h)
        r = self._rng
        for x in range(self._cols):
            self._heads[x] += self._speeds[x]
            head = int(self._heads[x])
            if head - self._lengths[x] > self._rows:
                # Recycle this column from the top with fresh params.
                self._heads[x] = r.uniform(-self._rows, -1)
                self._speeds[x] = r.uniform(0.4, 1.2)
                self._lengths[x] = r.randint(4, max(5, self._rows // 2))
            if 0 <= head < self._rows:
                self._grid[head][x] = r.choice(_GLYPHS)
        self.refresh()

    def render_line(self, y: int):  # type: ignore[override]
        from rich.segment import Segment
        from rich.style import Style
        from textual.strip import Strip

        width = max(1, self._cols)
        if y >= self._rows or not self._grid:
            return Strip([Segment(" " * width)], width)
        # This fbterm panel only renders green in bold ANSI form. Use the same hex
        # the theme uses (#00aa00 -> ANSI green 2, bold -> the \e[1;32m the glass
        # shows as true green). Named "green"/"bright_green" did not render here.
        # Only bold-green is available, so head vs trail can't differ in brightness;
        # the head is marked with reverse for a subtle highlight.
        bright = Style(color="#00aa00", bold=True, reverse=True)
        dim = Style(color="#00aa00", bold=True)
        segments: list[Segment] = []
        for x in range(self._cols):
            ch = self._grid[y][x]
            if ch == " ":
                segments.append(Segment(" "))
                continue
            head = int(self._heads[x])
            style = bright if y >= head - 1 else dim
            segments.append(Segment(ch, style))
        return Strip(segments, width)

    def get_content_width(self, container: Size, viewport: Size) -> int:
        return container.width

    def get_content_height(self, container: Size, viewport: Size, width: int) -> int:
        return container.height


class SkullPulse(Widget):
    """A centered ASCII skull that pulses brightness over time."""

    DEFAULT_CSS = """
    SkullPulse {
        width: 100%;
        height: 100%;
        background: black;
        color: $error;
        content-align: center middle;
        text-align: center;
    }
    """

    def __init__(self, art: str, **kwargs) -> None:
        super().__init__(**kwargs)
        self._art = art
        self._phase = 0

    def step(self) -> None:
        self._phase = (self._phase + 1) % 8
        self.refresh()

    def render(self):  # type: ignore[override]
        from rich.text import Text

        # Pulse via the 8-step phase. fbterm renders red only in bold ANSI form
        # (#aa0000 -> ANSI red 1, bold); "bright_red"/non-bold "red" show grey.
        # Only bold-red is available so the pulse is reverse-video, not brightness.
        bright = self._phase < 4
        style = "bold #aa0000 reverse" if bright else "bold #aa0000"
        return Text(self._art, style=style, justify="center")


class ScreenSaverScreen(DeckScreen):
    """Black-background animated screensaver; any key/click dismisses it."""

    # The screensaver owns the whole panel — hide the shared status bar.
    show_status_bar = False

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    ScreenSaverScreen {
        layout: vertical;
        background: black;
    }
    ScreenSaverScreen > Widget {
        width: 100%;
        height: 1fr;
    }
    """

    # Animation cadence (seconds). Rain wants to be snappier than the skull.
    _RAIN_FPS = 0.08
    _SKULL_FPS = 0.18

    def __init__(
        self,
        *,
        mode: str = "matrix",
        rng: random.Random | None = None,
        **kwargs,
    ) -> None:
        super().__init__(**kwargs)
        # Fall back to matrix if skull requested but the asset is missing.
        self._rng = rng
        self._mode = mode if mode in ("matrix", "skull") else "matrix"
        self._skull_art = load_skull() if self._mode == "skull" else None
        if self._mode == "skull" and self._skull_art is None:
            self._mode = "matrix"
        self._timer = None

    @property
    def mode(self) -> str:
        return self._mode

    def compose_content(self) -> ComposeResult:
        if self._mode == "skull" and self._skull_art is not None:
            yield SkullPulse(self._skull_art, id="saver-skull")
        else:
            yield MatrixRain(rng=self._rng, id="saver-rain")

    def on_mount(self) -> None:
        if self._mode == "skull":
            self._timer = self.set_interval(self._SKULL_FPS, self._tick)
        else:
            self._timer = self.set_interval(self._RAIN_FPS, self._tick)

    def on_unmount(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None

    def _tick(self) -> None:
        import contextlib

        from textual.css.query import NoMatches

        with contextlib.suppress(NoMatches):
            if self._mode == "skull":
                self.query_one("#saver-skull", SkullPulse).step()
            else:
                self.query_one("#saver-rain", MatrixRain).step()

    # -- dismissal: ANY key or click pops -------------------------------- #

    def on_key(self, event: Key) -> None:
        event.stop()
        self._dismiss()

    def on_click(self, event: Click) -> None:
        event.stop()
        self._dismiss()

    def on_mouse_down(self, event: MouseDown) -> None:
        event.stop()
        self._dismiss()

    def _dismiss(self) -> None:
        # Only pop if we're actually on top of the stack (avoid double-pop).
        if self.is_current:
            self.action_back()

    def action_back(self) -> None:
        self.app.pop_screen()
