# CyberDeckOS — System Info Screen

"""CPU / RAM / temperature / load telemetry, read on open and on Refresh.

No polling timer: on the slow SPI panel a per-second repaint is too costly, so
the snapshot is taken once when the screen opens and again on the Refresh button.
"""

from __future__ import annotations

import contextlib
import socket

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.css.query import NoMatches
from textual.widgets import Button, Static

from ..copyable import span
from ..services import system_stats as stats
from ._base import DeckScreen


def _bar(percent: float, width: int = 18) -> str:
    filled = int(round(percent / 100 * width))
    return "█" * filled + "░" * (width - filled)


class SystemInfoScreen(DeckScreen):
    """On-demand system telemetry from /proc + /sys."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    SystemInfoScreen { layout: vertical; }
    SystemInfoScreen #sys-header {
        height: auto;
        content-align: left middle;
        color: $text;
        background: $surface;
        padding: $deck-pad-x;
        border-bottom: solid $border;
    }
    SystemInfoScreen #sys-scroll { width: 100%; height: 1fr; padding: $deck-pad-x; }
    SystemInfoScreen #sys-body { height: auto; }
    SystemInfoScreen #sys-footer {
        height: auto;
        align: center middle;
        border-top: solid $border;
    }
    SystemInfoScreen #sys-footer Button { min-height: $deck-touch; margin: 0 $deck-gap; }
    """

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._prev: dict[str, tuple[int, int]] = {}

    def compose_content(self) -> ComposeResult:
        yield Static("📊  System Info", id="sys-header")
        with VerticalScroll(id="sys-scroll"):
            yield Static("Reading sensors…", id="sys-body", markup=True)
        with Horizontal(id="sys-footer", classes="deck-footer"):
            yield Button("Refresh", id="btn-refresh", variant="primary")
            yield Button("Back", id="btn-back")

    def on_mount(self) -> None:
        # On-demand only: read once when the screen opens. No timer — on the slow
        # SPI panel a per-second repaint is too costly; the Refresh button re-reads.
        self._prev = stats.read_cpu_times()
        self._refresh()

    def _refresh(self) -> None:
        snap = stats.snapshot()
        pct = stats.cpu_percent_from(self._prev, snap.cpu_times)
        self._prev = snap.cpu_times
        with contextlib.suppress(NoMatches):
            self.query_one("#sys-body", Static).update(self._render_body(snap, pct))

    def _render_body(self, snap: stats.Snapshot, pct: dict[str, float]) -> str:
        lines: list[str] = []
        try:
            hostname = socket.gethostname()
        except OSError:
            hostname = ""
        if hostname:
            # Forced hostname kind so a dot-less name is still tap-to-copy.
            lines.append(f"[b]Host[/b]  {span(hostname, 'hostname')}")
        lines.append(f"[b $accent]{snap.model}[/]")
        freq = ""
        if snap.freqs_mhz:
            freq = f"  @ {sum(snap.freqs_mhz) / len(snap.freqs_mhz) / 1000:.2f} GHz"
        lines.append(f"{snap.cores} cores{freq}    up {stats.format_uptime(snap.uptime_s)}")
        lines.append("")

        total = pct.get("cpu", 0.0)
        lines.append(f"[b]CPU[/b]  ▕{_bar(total)}▏ {total:4.0f}%")
        cores = sorted(
            (k for k in pct if k != "cpu"),
            key=lambda n: int(n[3:]) if n[3:].isdigit() else 0,
        )
        for name in cores:
            lines.append(f"  {name:<5} ▕{_bar(pct[name], 12)}▏ {pct[name]:4.0f}%")
        lines.append("")

        m = snap.mem
        lines.append(
            f"[b]RAM[/b]  ▕{_bar(m.percent)}▏ {m.percent:4.0f}%"
            f"   {m.used_kb // 1024} / {m.total_kb // 1024} MiB"
        )
        lines.append("")

        if snap.temps:
            lines.append("[b]Temps[/b]")
            for label, c in snap.temps:
                glyph = "🔥" if c >= 75 else ""
                lines.append(f"  {label:<14} {c:5.1f} °C {glyph}")
            lines.append("")

        la = snap.load
        lines.append(f"[b]Load[/b]  {la[0]:.2f}  {la[1]:.2f}  {la[2]:.2f}   (1m 5m 15m)")
        return "\n".join(lines)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-refresh":
            self._refresh()
        elif event.button.id == "btn-back":
            self.action_back()

    def action_back(self) -> None:
        self.app.pop_screen()
