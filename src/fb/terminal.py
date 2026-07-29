# CyberDeck framebuffer HMI — PTY-backed VT terminal screen

"""Run a command in a pseudo-terminal and paint it onto the panel ourselves.

The HMI owns ``/dev/fb0`` and the input devices directly, so there is no tty to
hand a child process — we *are* the terminal. This module is that terminal:

- :class:`PtySession` forks the command into a pseudo-terminal, reads its output
  non-blocking, and writes keystrokes back (SIGTERM + reap on close).
- :class:`pyte.Screen` (via :class:`pyte.ByteStream`) is the VT emulator: it
  turns the raw byte stream into a grid of cells (char + fg/bg/attrs). We do not
  parse escape sequences by hand.
- :class:`TerminalRenderer` paints that cell grid with our monospace font into
  the compositor canvas, one row at a time, so only *dirty* rows cross the slow
  SPI bus (same discipline as ``Compositor.render_region``).
- :class:`TerminalController` ties them together behind the usual chrome: a top
  band with the command, a bottom bar with **Back** (kill the child + return),
  and the cell grid between them.

The runtime drives it: ``run:<cat>:<tool>`` opens a controller, each loop tick
calls :meth:`TerminalController.pump`, and Back / ``esc`` calls
:meth:`TerminalController.close`.
"""

from __future__ import annotations

import contextlib
import errno
import logging
import os
import re
import signal
import struct
import time
from typing import TYPE_CHECKING

import pyte
from PIL import ImageFont

from src.fb import layout
from src.fb.colors import resolve_color
from src.fb.models import ScreenDef

if TYPE_CHECKING:
    from src.fb.canvas import Canvas
    from src.fb.compositor import Compositor

logger = logging.getLogger(__name__)

Box = tuple[int, int, int, int]  # (x, y, w, h)
RGB = tuple[int, int, int]

FONT_SIZE = 12  # DejaVuSansMono @12 → 7x15 cells → 45 cols (legible on the 2.8" panel)
TERM_ENV = "xterm-256color"

# The content grid sits between the top command band and the Back bar.
GRID_X = 0
GRID_Y = layout.STATUSBAR_H
GRID_W = layout.PANEL_W
GRID_H = layout.BOTTOMBAR_Y - layout.STATUSBAR_H

_MONO_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",  # deck (Armbian/Debian)
    "DejaVuSansMono.ttf",  # let Pillow search the system font dirs
)
_font_cache: dict[int, ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}

# Standard xterm ANSI palette (base + bright). pyte names cells by these colour
# words; unknown names fall back to the theme default so tool colour is faithful
# without hand-mapping every 256-colour index.
_ANSI: dict[str, RGB] = {
    "black": (0, 0, 0),
    "red": (205, 0, 0),
    "green": (0, 205, 0),
    "brown": (205, 205, 0),  # pyte's name for ANSI yellow
    "yellow": (205, 205, 0),
    "blue": (0, 0, 238),
    "magenta": (205, 0, 205),
    "cyan": (0, 205, 205),
    "white": (229, 229, 229),
}
_ANSI_BRIGHT: dict[str, RGB] = {
    "black": (127, 127, 127),
    "red": (255, 0, 0),
    "green": (0, 255, 0),
    "brown": (255, 255, 0),
    "yellow": (255, 255, 0),
    "blue": (92, 92, 255),
    "magenta": (255, 0, 255),
    "cyan": (0, 255, 255),
    "white": (255, 255, 255),
}
_HEX6 = re.compile(r"[0-9a-fA-F]{6}$")


def _load_mono(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """DejaVuSansMono at *size*, else fontconfig, else Pillow's built-in. Cached."""
    font = _font_cache.get(size)
    if font is not None:
        return font
    for candidate in _MONO_CANDIDATES:
        try:
            font = ImageFont.truetype(candidate, size)
            break
        except OSError:
            continue
    else:
        font = _fc_mono(size) or ImageFont.load_default(size)
    _font_cache[size] = font
    return font


def _fc_mono(size: int) -> ImageFont.FreeTypeFont | None:
    """Ask fontconfig for a DejaVu Sans Mono path (dev boxes; not on the deck)."""
    import subprocess

    try:
        out = subprocess.run(
            ["fc-match", "DejaVu Sans Mono", "--format=%{file}"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        path = out.stdout.strip()
        if path:
            return ImageFont.truetype(path, size)
    except (OSError, ValueError):
        pass
    return None


def cell_size(size: int = FONT_SIZE) -> tuple[int, int]:
    """Pixel (width, height) of one monospace cell at *size* (advance × line)."""
    font = _load_mono(size)
    advance = font.getlength("M")
    # Round to the nearest whole pixel: a fractional advance (e.g. 6.02) is a
    # sub-pixel pen step, not a wider glyph — ceiling it would waste a column and
    # drift the grid. Glyphs are drawn per-cell, so any tiny overhang can't
    # accumulate into clipping.
    width = max(1, round(advance))
    try:
        ascent, descent = font.getmetrics()
        height = ascent + descent
    except AttributeError:  # bitmap fallback
        height = size + 3
    return width, height


# ── colour resolution ────────────────────────────────────────────────────────


def _resolve_cell_color(
    name: str, *, bold: bool, is_fg: bool, prefs: dict[str, str] | None
) -> RGB | None:
    """Map a pyte cell colour word to RGB; None means 'use the panel default'."""
    if name == "default":
        return None
    table = _ANSI_BRIGHT if (bold and is_fg) else _ANSI
    if name in table:
        return table[name]
    if _HEX6.match(name):
        return (int(name[0:2], 16), int(name[2:4], 16), int(name[4:6], 16))
    return None


# ── PTY session ──────────────────────────────────────────────────────────────


class PtySession:
    """A child command in a pseudo-terminal: non-blocking read, write, kill."""

    def __init__(
        self,
        argv: list[str],
        *,
        env: dict[str, str] | None = None,
        cwd: str | None = None,
        size: tuple[int, int] = (24, 80),  # (rows, cols)
    ) -> None:
        self.argv = argv
        self.env = env
        self.cwd = cwd
        self.rows, self.cols = size
        self.pid = -1
        self.master = -1
        self._exited = False
        self.status: int | None = None

    def start(self) -> PtySession:
        """Fork the command into a PTY; the master fd is set non-blocking."""
        import pty

        pid, master = pty.fork()
        if pid == 0:  # child — its stdio is already the PTY slave
            try:
                if self.cwd:
                    os.chdir(self.cwd)
                env = self.env if self.env is not None else dict(os.environ)
                os.execvpe(self.argv[0], self.argv, env)
            except Exception:  # noqa: BLE001 — child must not raise back into Python
                os._exit(127)
        self.pid = pid
        self.master = master
        self._set_winsize()
        os.set_blocking(master, False)
        return self

    def _set_winsize(self) -> None:
        import fcntl
        import termios

        packed = struct.pack("HHHH", self.rows, self.cols, 0, 0)
        with contextlib.suppress(OSError):
            fcntl.ioctl(self.master, termios.TIOCSWINSZ, packed)

    def read(self, maxbytes: int = 65536) -> bytes:
        """Read available output, or ``b''`` when nothing is ready / at EOF."""
        if self.master < 0:
            return b""
        try:
            data = os.read(self.master, maxbytes)
        except BlockingIOError:
            return b""
        except OSError as exc:
            if exc.errno == errno.EIO:  # Linux signals child exit as EIO here
                self._exited = True
                return b""
            raise
        if data == b"":  # EOF
            self._exited = True
        return data

    def write(self, data: bytes) -> int:
        """Write keystrokes to the child; 0 on a closed/broken PTY."""
        if self.master < 0:
            return 0
        try:
            return os.write(self.master, data)
        except OSError:
            return 0

    def alive(self) -> bool:
        """Reap the child non-blocking; False once it has exited."""
        if self._exited or self.pid < 0:
            return not self._exited and self.pid >= 0
        try:
            pid, status = os.waitpid(self.pid, os.WNOHANG)
        except ChildProcessError:
            self._exited = True
            return False
        if pid == self.pid:
            self._exited = True
            self.status = status
            return False
        return True

    def close(self) -> None:
        """SIGTERM the child, reap it (SIGKILL fallback), close the PTY."""
        if self.pid >= 0 and not self._exited:
            with contextlib.suppress(OSError):
                os.kill(self.pid, signal.SIGTERM)
            if not self._reap(0.4):
                with contextlib.suppress(OSError):
                    os.kill(self.pid, signal.SIGKILL)
                self._reap(0.4)
        if self.master >= 0:
            with contextlib.suppress(OSError):
                os.close(self.master)
            self.master = -1

    def _reap(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                pid, status = os.waitpid(self.pid, os.WNOHANG)
            except ChildProcessError:
                self._exited = True
                return True
            if pid == self.pid:
                self._exited = True
                self.status = status
                return True
            time.sleep(0.02)
        return False


# ── cell-grid renderer ───────────────────────────────────────────────────────


class TerminalRenderer:
    """Paint a :class:`pyte.Screen` grid into a canvas, row by row."""

    def __init__(
        self,
        canvas: Canvas,
        origin: tuple[int, int],
        cell: tuple[int, int],
        cols: int,
        prefs: dict[str, str] | None = None,
        *,
        font_size: int = FONT_SIZE,
    ) -> None:
        self.canvas = canvas
        self.x0, self.y0 = origin
        self.cell_w, self.cell_h = cell
        self.cols = cols
        self.prefs = prefs
        self.font = _load_mono(font_size)
        self.default_fg = resolve_color("text", prefs)
        self.default_bg = resolve_color("bg", prefs)
        self.cursor_color = resolve_color("accent", prefs)

    def row_box(self, y: int) -> Box:
        """Pixel box of grid row *y* (full grid width)."""
        return (self.x0, self.y0 + y * self.cell_h, self.cols * self.cell_w, self.cell_h)

    def paint_row(self, screen: pyte.Screen, y: int, *, cursor_col: int | None = None) -> Box:
        """Paint row *y* (with an optional block cursor) and return its pixel box."""
        x0, py, w, h = self.row_box(y)
        self.canvas.fill_rect(x0, py, w, h, self.default_bg)
        row = screen.buffer[y]
        for col, char in row.items():
            if col >= self.cols:
                continue
            self._paint_cell(col, py, char)
        if cursor_col is not None and 0 <= cursor_col < self.cols:
            self._paint_cursor(row, cursor_col, py)
        return (x0, py, w, h)

    def _paint_cell(self, col: int, py: int, char: pyte.screens.Char) -> None:
        fg = _resolve_cell_color(char.fg, bold=char.bold, is_fg=True, prefs=self.prefs)
        bg = _resolve_cell_color(char.bg, bold=char.bold, is_fg=False, prefs=self.prefs)
        fg = fg if fg is not None else self.default_fg
        bg = bg if bg is not None else self.default_bg
        if char.reverse:
            fg, bg = bg, fg
        px = self.x0 + col * self.cell_w
        if bg != self.default_bg:
            self.canvas.fill_rect(px, py, self.cell_w, self.cell_h, bg)
        data = char.data
        if data and data.strip():
            self.canvas.draw.text((px, py), data, font=self.font, fill=fg)

    def _paint_cursor(self, row, col: int, py: int) -> None:  # noqa: ANN001 — pyte row map
        px = self.x0 + col * self.cell_w
        self.canvas.fill_rect(px, py, self.cell_w, self.cell_h, self.cursor_color)
        char = row.get(col)
        data = char.data if char is not None else " "
        if data and data.strip():
            self.canvas.draw.text((px, py), data, font=self.font, fill=self.default_bg)


# ── chrome frame ─────────────────────────────────────────────────────────────


BG_W = 52  # "BG" (background/detach) button, right of Back
BG_X = layout.BACK_X + layout.BACK_W + 6
HINT_X = BG_X + BG_W + 6

# The keyboard rule, on the panel where it can be found. Esc reaches the child
# untouched — vim, less and htop all need it, and a deck that eats Esc can't run
# them. Back is Ctrl+Backspace instead (``Runtime._handle_terminal``): nothing
# sends it, so no tool loses a key to the HMI. Replaced by the exit status once
# the child finishes.
KEY_HINT = "^⌫=back"
# Lines of history kept above the visible grid. 1000 rows of 45 cells is cheap
# next to a PTY, and covers the output of a scan worth walking away from.
SCROLLBACK_LINES = 1000


def terminal_frame(title: str) -> ScreenDef:
    """The terminal chrome: command band on top, cell area, Back/BG bar below.

    **Back** kills the child and returns; **BG** leaves it running and returns to
    the menu — the runtime keeps pumping it and lists it on the Jobs page, so a
    long scan doesn't pin the panel. The right of the bar carries
    :data:`KEY_HINT` until the child exits, then its exit status.
    """
    ttl = title if len(title) <= 50 else title[:47] + "..."
    data = {
        "id": "terminal",
        "background": "bg",
        "regions": [
            {
                "id": "topbar",
                "rect": [0, 0, layout.PANEL_W, layout.STATUSBAR_H],
                "z": 10,
                "fill": "surface",
            },
            {
                "id": "ttitle",
                "rect": [4, 0, layout.PANEL_W - 8, layout.STATUSBAR_H],
                "z": 11,
                "text": {"value": ttl, "color": "muted", "size": 11, "align": "left"},
            },
            {"id": "term", "rect": [GRID_X, GRID_Y, GRID_W, GRID_H], "z": 0, "fill": "bg"},
            # The whole bottom strip backs out — a big, forgiving touch target so
            # a tap lands it even when the panel calibration is rough.
            {
                "id": "bottombar",
                "rect": [0, layout.BOTTOMBAR_Y, layout.PANEL_W, layout.BOTTOMBAR_H],
                "z": 10,
                "fill": "black",
                "touch": {"action": "back"},
            },
            {
                "id": "btn-back",
                "rect": [layout.BACK_X, layout.BTN_Y, layout.BACK_W, layout.BTN_H],
                "z": 11,
                "fill": "muted",
                "text": {"value": "< BACK", "color": "bg", "size": 12, "align": "center"},
                "touch": {"action": "back"},
            },
            {
                "id": "btn-bg",
                "rect": [BG_X, layout.BTN_Y, BG_W, layout.BTN_H],
                "z": 11,
                "fill": "surface",
                "text": {"value": "BG", "color": "accent", "size": 12, "align": "center"},
                "touch": {"action": "term:bg"},
            },
            {
                "id": "thint",
                "rect": [
                    HINT_X,
                    layout.BTN_Y,
                    layout.PANEL_W - HINT_X - layout.MARGIN,
                    layout.BTN_H,
                ],
                "z": 11,
                "text": {"value": KEY_HINT, "color": "muted", "size": 11, "align": "right"},
            },
        ],
    }
    return ScreenDef.model_validate(data).resolve()


# ── controller ───────────────────────────────────────────────────────────────


class TerminalController:
    """Own the PTY, the VT emulator, and the framed cell grid for one run."""

    def __init__(
        self,
        comp: Compositor,
        prefs: dict[str, str] | None = None,
        *,
        font_size: int = FONT_SIZE,
    ) -> None:
        self.comp = comp
        self.fb = comp.fb
        self.prefs = prefs
        self.font_size = font_size
        self.cell_w, self.cell_h = cell_size(font_size)
        self.cols = GRID_W // self.cell_w
        self.rows = GRID_H // self.cell_h
        self.session: PtySession | None = None
        self.stream: pyte.ByteStream | None = None
        self.screen: pyte.Screen | None = None
        self.renderer: TerminalRenderer | None = None
        self.frame: ScreenDef | None = None
        self.exited = False
        self.title = ""
        # False while backgrounded: the PTY is still read and the emulator still
        # advances (so reattaching shows the real current screen), but nothing is
        # painted — the panel belongs to whatever the user navigated to.
        self.visible = True
        self._last_cursor_row = 0

    @property
    def pid(self) -> int:
        """The child's pid, or -1 when nothing is running."""
        return self.session.pid if self.session is not None else -1

    def open(self, command: str, *, title: str | None = None) -> None:
        """Paint the frame, spawn *command* in a PTY, and show the first frame."""
        # HistoryScreen, not Screen: it keeps scrolled-off lines so Nav/Scroll can
        # walk back through them. ratio is set so one prev_page/next_page moves
        # exactly ONE line (pyte uses ceil(lines * ratio)); pages are built from
        # that, which gives the encoder line-granularity it would not otherwise get.
        self.screen = pyte.HistoryScreen(
            self.cols, self.rows, history=SCROLLBACK_LINES, ratio=1.0 / self.rows
        )
        self.stream = pyte.ByteStream(self.screen)
        self.title = title or command
        self.visible = True
        self.frame = terminal_frame(self.title)
        self.comp.render(self.frame)
        self.renderer = TerminalRenderer(
            self.comp.canvas,
            (GRID_X, GRID_Y),
            (self.cell_w, self.cell_h),
            self.cols,
            self.prefs,
            font_size=self.font_size,
        )
        env = dict(os.environ)
        env.update(TERM=TERM_ENV, COLUMNS=str(self.cols), LINES=str(self.rows))
        self.session = PtySession(
            ["/bin/bash", "-c", command], env=env, size=(self.rows, self.cols)
        ).start()
        self.exited = False
        self._last_cursor_row = 0
        self._render_rows(range(self.rows))

    def pump(self) -> None:
        """Read the PTY, advance the emulator, blit changed rows. Cheap when idle."""
        if self.session is None or self.screen is None:
            return
        was_scrolled = self.scrolled
        data = self.session.read()
        if data:
            self.stream.feed(data)  # type: ignore[union-attr]
        # pyte's HistoryScreen snaps the view back to the live tail as soon as new
        # output arrives, so the "-N ▲" indicator would otherwise lie.
        if (
            was_scrolled
            and not self.scrolled
            and self._set_hint(self._scroll_hint())
            and self.visible
            and self.frame is not None
        ):
            self.comp.render_region(self.frame, "thint")
        if not self.exited and not self.session.alive():
            leftover = self.session.read()
            if leftover:
                self.stream.feed(leftover)  # type: ignore[union-attr]
            self._mark_exited()
        dirty = {r for r in self.screen.dirty if 0 <= r < self.rows}
        self.screen.dirty.clear()
        cursor_row = self.screen.cursor.y
        if not self.screen.cursor.hidden and not self.exited:
            dirty.add(cursor_row)
            dirty.add(self._last_cursor_row)
            self._last_cursor_row = cursor_row
        if dirty and self.visible:
            self._render_rows(sorted(dirty))

    def redraw(self) -> None:
        """Repaint the whole terminal — after a reattach or a screensaver wake."""
        if self.frame is None or self.screen is None:
            return
        self.visible = True
        if self.exited:
            self._set_hint(self._exit_hint())  # the frame is about to be painted
        self.comp.render(self.frame)
        self._render_rows(range(self.rows))

    def send(self, data: bytes) -> None:
        """Forward keystrokes to the child (used once a keyboard is wired)."""
        if self.session is not None:
            self.session.write(data)

    # --- scrollback ----------------------------------------------------------

    @property
    def scrolled(self) -> bool:
        """True while the view is somewhere above the live tail."""
        return self.screen is not None and bool(self.screen.history.bottom)

    @property
    def scroll_offset(self) -> int:
        """How many lines above the live tail the view currently sits."""
        return len(self.screen.history.bottom) if self.screen is not None else 0

    def scroll(self, lines: int) -> bool:
        """Move the view *lines* rows through history; negative = older.

        Returns True if the view actually moved, so the caller can tell a real
        scroll from hitting either end (the runtime uses that to stay quiet
        rather than repaint on every blocked nudge).
        """
        if self.screen is None or lines == 0:
            return False
        before = self.screen.history.position
        step = self.screen.prev_page if lines < 0 else self.screen.next_page
        for _ in range(abs(lines)):
            step()
        if self.screen.history.position == before:
            return False
        self._after_scroll()
        return True

    def scroll_page(self, pages: int) -> bool:
        """Move whole screens' worth, built from the one-line step."""
        return self.scroll(pages * max(1, self.rows - 1))

    def to_live(self) -> bool:
        """Jump back to the live tail (Select). True if the view moved."""
        if self.screen is None or not self.scrolled:
            return False
        # bounded: each next_page consumes one line of history.bottom
        for _ in range(SCROLLBACK_LINES + self.rows):
            before = self.screen.history.position
            self.screen.next_page()
            if self.screen.history.position == before:
                break
            if not self.screen.history.bottom:
                break
        self._after_scroll()
        return True

    def _after_scroll(self) -> None:
        """Repaint the whole grid and refresh the hint after a view change.

        pyte marks every row dirty on a page move, and the rows now hold history
        rather than live output, so a full repaint is the honest thing — and it
        is the safe fbtft write shape anyway.
        """
        if self.screen is None:
            return
        self.screen.dirty.clear()
        if not self.visible:
            return
        if self._set_hint(self._scroll_hint()) and self.frame is not None:
            self.comp.render_region(self.frame, "thint")
        self._render_rows(range(self.rows))

    def _scroll_hint(self) -> str:
        if self.scrolled:
            return f"-{self.scroll_offset} ▲ sel=live"
        return self._exit_hint() if self.exited else KEY_HINT

    def close(self) -> None:
        """Kill the child and drop all state (the runtime repaints the caller)."""
        if self.session is not None:
            self.session.close()
        self.session = None
        self.stream = None
        self.screen = None
        self.renderer = None
        self.frame = None

    # --- internals -----------------------------------------------------------

    def _render_rows(self, rows) -> None:  # noqa: ANN001 — any int iterable
        assert self.renderer is not None and self.screen is not None
        rows = sorted(rows)
        if not rows:
            return
        cursor_row = self.screen.cursor.y
        # No cursor while scrolled back: its coordinates belong to the live tail,
        # so drawing it over history would point at an unrelated cell.
        show_cursor = not self.screen.cursor.hidden and not self.exited and not self.scrolled
        for y in rows:
            cursor_col = self.screen.cursor.x if (show_cursor and y == cursor_row) else None
            self.renderer.paint_row(self.screen, y, cursor_col=cursor_col)
        # Coalesce the dirty rows into ONE full-width, stride-aligned write. A
        # partial-width blit (row_len != stride) writes per scanline, and each
        # scanline schedules its own fbtft SPI panel update — at grid refresh
        # rates that floods the deferred-io path and wedges the panel/kernel.
        # One contiguous span is the same write shape as blit_full (proven safe);
        # any clean rows swept up in the span already hold correct pixels.
        y_top = GRID_Y + rows[0] * self.cell_h
        y_bot = GRID_Y + (rows[-1] + 1) * self.cell_h
        data = self.comp.canvas.to_rgb565((0, y_top, layout.PANEL_W, y_bot))
        self.fb.blit_rect(0, y_top, layout.PANEL_W, y_bot - y_top, data)

    def _mark_exited(self) -> None:
        self.exited = True
        if self.frame is None:
            return
        if self._set_hint(self._exit_hint()) and self.visible:
            self.comp.render_region(self.frame, "thint")

    def _exit_hint(self) -> str:
        code = self.session.status if self.session is not None else None
        return "done - Back" if not code else f"exit {os.waitstatus_to_exitcode(code)} - Back"

    def _set_hint(self, text: str) -> bool:
        """Update the bottom-bar hint text in the frame; True if it was found."""
        if self.frame is None:
            return False
        for region in self.frame.regions:
            if region.id == "thint" and region.text is not None:
                region.text["value"] = text
                return True
        return False
