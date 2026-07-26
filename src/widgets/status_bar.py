# CyberDeckOS — Status Bar

"""A persistent top strip: network · running jobs · clock.

Docked to the top of every navigable screen (via ``DeckScreen``). Cheap polling:
clock + jobs every second, network every few seconds. Network/jobs come from
:mod:`src.services.netinfo` and Textual's worker manager respectively.
"""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.css.query import NoMatches
from textual.widget import Widget
from textual.widgets import Static
from textual.worker import WorkerState

from ..services import netinfo, power
from ..services.prefs import ClockConfig, format_clock

_NET_EVERY = 5  # refresh network info every N ticks
_BAT_EVERY = 10  # refresh battery every N ticks (slow-moving)


class StatusBar(Widget):
    """Top status strip. Mount once per screen (it's cheap)."""

    DEFAULT_CSS = """
    /* text-style: bold is mandatory on the fbterm panel — it only renders ANSI
       colours in bold form; non-bold shows grey. Bars must carry bold too. */
    StatusBar {
        dock: top;
        height: 1;
        width: 100%;
        background: $surface;
        color: $text;
        text-style: bold;
    }
    StatusBar Horizontal { height: 1; width: 100%; }
    StatusBar #sb-left  { width: 1fr; height: 1; content-align: left middle; padding: $deck-pad-x; }
    StatusBar #sb-right { width: auto; height: 1; content-align: right middle; padding: $deck-pad-x; }
    /* Segments are [@click] links; keep them bold (needed for colour) but not
       underlined, so they read as bar text, not hyperlinks. */
    StatusBar Static {
        text-style: bold;
        link-color: $text;
        link-style: bold;
        link-color-hover: $text;
        link-background-hover: $surface;
        link-style-hover: bold;
    }
    """

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._timer = None
        self._ticks = 0
        self._net = "…"
        self._bat = ""
        # Last rendered strings — we only repaint when they actually change, so
        # an idle deck (clock is HH:MM, no jobs) costs one repaint per MINUTE,
        # not per second. Critical on the slow SPI panel where every flush is
        # visibly drawn line-by-line.
        self._last_left: str | None = None
        self._last_right: str | None = None

    def compose(self) -> ComposeResult:
        # markup=True so each segment can be a [@click=…] link to its detail
        # screen (touch/mouse both dispatch it).
        with Horizontal():
            yield Static("", id="sb-left", markup=True)
            yield Static("", id="sb-right", markup=True)

    def on_mount(self) -> None:
        self._refresh_net()
        self._refresh_bat()
        self._tick()
        self._timer = self.set_interval(1.0, self._tick)

    def on_unmount(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None

    def _refresh_net(self) -> None:
        # Icons only (no IP text) — one per live interface, built dynamically.
        self._net = netinfo.status_icons()

    def _refresh_bat(self) -> None:
        try:
            bat = power.discover()
        except Exception:
            bat = None
        if bat is not None and bat.percent is not None:
            glyph = "⚡" if bat.charging else "▮"
            self._bat = f"{glyph} {bat.percent}%"
        else:
            self._bat = ""

    def _clip_segment(self) -> str:
        """📋 with the entry count — a tap opens the full clipboard history.

        Hidden when empty so the strip stays clean until the first copy.
        """
        clip = getattr(self.app, "deck_clipboard", None)
        count = len(clip.entries) if clip is not None else 0
        return f"[@click=app.open('clipboard')]▤ {count}[/]   " if count else ""

    def _running_jobs(self) -> int:
        try:
            return sum(1 for w in self.app.workers if w.state == WorkerState.RUNNING)
        except Exception:
            return 0

    def _clock(self) -> str:
        prefs = getattr(self.app, "prefs", None)
        cfg = prefs.clock if prefs is not None else ClockConfig()
        return format_clock(cfg)

    def _tick(self) -> None:
        self._ticks += 1
        if self._ticks % _NET_EVERY == 0:
            self._refresh_net()
        if self._ticks % _BAT_EVERY == 0:
            self._refresh_bat()
        jobs = self._running_jobs()
        clock = self._clock()
        # Each segment is a click link to its detail screen (app.action_open).
        clock_seg = f"[@click=app.open('clock')]{clock}[/]"
        jobs_seg = f"[@click=app.open('jobs')]⚙ {jobs}[/]   "
        clip_seg = self._clip_segment()
        right_core = f"{jobs_seg}{clock_seg}" if jobs else clock_seg
        right = f"{clip_seg}{right_core}"
        net_seg = f"[@click=app.open('network')]{self._net}[/]"
        bat_seg = f"[@click=app.open('battery')]{self._bat}[/]   "
        left = f"{bat_seg}{net_seg}" if self._bat else net_seg
        try:
            if left != self._last_left:
                self.query_one("#sb-left", Static).update(left)
                self._last_left = left
            if right != self._last_right:
                self.query_one("#sb-right", Static).update(right)
                self._last_right = right
        except NoMatches:
            pass
