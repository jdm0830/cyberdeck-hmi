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
    StatusBar {
        dock: top;
        height: 1;
        width: 100%;
        background: $surface;
        color: $text-muted;
    }
    StatusBar Horizontal { height: 1; width: 100%; }
    StatusBar #sb-left  { width: 1fr; height: 1; content-align: left middle; padding: $deck-pad-x; }
    StatusBar #sb-right { width: auto; height: 1; content-align: right middle; padding: $deck-pad-x; }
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
        with Horizontal():
            yield Static("", id="sb-left")
            yield Static("", id="sb-right")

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
        glyph = "📶" if netinfo.is_wifi() else "🌐"
        status = netinfo.network_status()
        self._net = f"{glyph} {status}" if status != "offline" else "✖ offline"

    def _refresh_bat(self) -> None:
        try:
            bat = power.discover()
        except Exception:
            bat = None
        if bat is not None and bat.percent is not None:
            glyph = "⚡" if bat.charging else "🔋"
            self._bat = f"{glyph} {bat.percent}%"
        else:
            self._bat = ""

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
        right = f"⚙ {jobs}   {clock}" if jobs else clock
        left = f"{self._bat}   {self._net}" if self._bat else self._net
        try:
            if left != self._last_left:
                self.query_one("#sb-left", Static).update(left)
                self._last_left = left
            if right != self._last_right:
                self.query_one("#sb-right", Static).update(right)
                self._last_right = right
        except NoMatches:
            pass
