# CyberDeckOS — Battery Screen

"""Live battery telemetry: %, status, voltage, est runtime, with a bar.

Backed by :mod:`src.services.power` (``/sys/class/power_supply``). On a dev box
with no battery the screen shows a friendly note instead of crashing. Refreshes
once a second; the timer is stopped on unmount.
"""

from __future__ import annotations

import contextlib

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.css.query import NoMatches
from textual.widgets import Button, Static

from ..services import power
from ._base import DeckScreen


def _bar(percent: int, width: int = 18) -> str:
    filled = int(round(percent / 100 * width))
    return "█" * filled + "░" * (width - filled)


class BatteryScreen(DeckScreen):
    """Auto-refreshing battery status from /sys/class/power_supply."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    BatteryScreen { layout: vertical; }
    BatteryScreen #bat-header {
        height: auto;
        content-align: left middle;
        color: $text;
        background: $surface;
        padding: 0 1;
        border-bottom: solid $border;
    }
    BatteryScreen #bat-scroll { width: 100%; height: 1fr; padding: 0 1; }
    BatteryScreen #bat-body { height: auto; }
    BatteryScreen .info { height: auto; color: $text-muted; padding: 1 0; }
    BatteryScreen #bat-footer {
        height: auto;
        align: center middle;
        border-top: solid $border;
    }
    BatteryScreen #bat-footer Button { min-height: 3; margin: 0 1; }
    """

    def __init__(self, root=None, **kwargs) -> None:
        super().__init__(**kwargs)
        # Allow a sysfs root override for tests; otherwise auto-discover.
        self._root = root
        self._timer = None

    def _read(self) -> power.Battery | None:
        if self._root is not None:
            return power.discover(root=self._root)
        return power.discover()

    def compose_content(self) -> ComposeResult:
        yield Static("🔋  Battery", id="bat-header")
        with VerticalScroll(id="bat-scroll"):
            yield Static("Reading battery…", id="bat-body", markup=True)
        with Horizontal(id="bat-footer"):
            yield Button("Back", id="btn-back")

    def on_mount(self) -> None:
        self._refresh()
        self._timer = self.set_interval(1.0, self._refresh)

    def on_unmount(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None

    def _refresh(self) -> None:
        with contextlib.suppress(NoMatches):
            self.query_one("#bat-body", Static).update(self._render_body(self._read()))

    def _render_body(self, bat: power.Battery | None) -> str:
        if bat is None:
            return (
                "[$text-muted]No battery found under /sys/class/power_supply.\n"
                "(Expected on a dev machine; the deck's battery HAT exposes one.)[/]"
            )
        lines: list[str] = []
        lines.append(f"[b $accent]{bat.name}[/]")
        glyph = "⚡" if bat.charging else "🔋"
        lines.append(f"{glyph} {bat.status}")
        lines.append("")

        pct = bat.percent
        if pct is not None:
            lines.append(f"[b]Charge[/b]  ▕{_bar(pct)}▏ {pct:3d}%")
        else:
            lines.append("[b]Charge[/b]  unknown")
        lines.append("")

        if bat.voltage_v is not None:
            lines.append(f"[b]Voltage[/b]   {bat.voltage_v:5.2f} V")
        if bat.current_a is not None:
            lines.append(f"[b]Current[/b]   {bat.current_a:5.2f} A")

        label = "Time to full" if bat.charging else "Time to empty"
        lines.append(f"[b]{label}[/b]  {power.format_runtime(bat.runtime_min)}")
        return "\n".join(lines)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-back":
            self.action_back()

    def action_back(self) -> None:
        self.app.pop_screen()
