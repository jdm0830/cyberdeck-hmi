# CyberDeckOS — Network Detail Screen

"""Per-interface network detail, opened from the status-bar 🌐/📶/🔌 icons.

Loops over the device's live interfaces (:func:`netinfo.list_interfaces`) — Wi-Fi,
ethernet ports, whatever is present — so nothing is hard-coded; plug in a second
ethernet and it just appears.
"""

from __future__ import annotations

import contextlib

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.css.query import NoMatches
from textual.widgets import Button, Static

from ..copyable import span
from ..services import netinfo
from ._base import DeckScreen


class NetworkScreen(DeckScreen):
    """Live view of every network interface + internet reachability."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    NetworkScreen { layout: vertical; }
    NetworkScreen #net-header {
        height: auto;
        content-align: left middle;
        color: $text;
        background: $surface;
        padding: $deck-pad-x;
        border-bottom: solid $border;
    }
    NetworkScreen #net-scroll { width: 100%; height: 1fr; padding: $deck-pad-x; }
    NetworkScreen #net-body { height: auto; }
    NetworkScreen #net-footer { height: auto; border-top: solid $border; }
    """

    def compose_content(self) -> ComposeResult:
        yield Static("🌐  Network", id="net-header")
        with VerticalScroll(id="net-scroll"):
            yield Static(self._render_body(), id="net-body", markup=True)
        with Horizontal(id="net-footer", classes="deck-footer"):
            yield Button("Modes", id="btn-modes")
            yield Button("Refresh", id="btn-refresh")
            yield Button("Back", id="btn-back")

    def on_mount(self) -> None:
        self._reload()

    def _reload(self) -> None:
        with contextlib.suppress(NoMatches):
            self.query_one("#net-body", Static).update(self._render_body())

    def _render_body(self) -> str:
        # Every address/host below is a copyable span — a single tap copies it
        # (no OS clipboard under fbterm; see src/copyable.py + app.action_copy).
        internet = netinfo.primary_ip()
        lines = [
            "[b $accent]Internet[/]  "
            + (
                f"[$success]online[/] · {span(internet, 'ipv4')}"
                if internet
                else "[$error]offline[/]"
            ),
            "",
        ]
        ifaces = netinfo.list_interfaces()
        if not ifaces:
            lines.append("[$text-muted]No physical interfaces found.[/]")
            return "\n".join(lines)

        for iface in ifaces:
            if iface.ip:
                state = span(iface.ip, "ipv4")
            else:
                state = "[$success]up[/]" if iface.up else "[$text-muted]down[/]"
            lines.append(f"{iface.icon}  [b]{span(iface.label)}[/b]")
            lines.append(f"   {span(iface.name)}   {state}")
            if iface.ipv6:
                lines.append(f"   {span(iface.ipv6, 'ipv6')}")
            if iface.mac:
                lines.append(f"   [$text-muted]mac[/] {span(iface.mac, 'mac')}")
            lines.append("")
        return "\n".join(lines).rstrip()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-back":
            self.action_back()
        elif bid == "btn-refresh":
            self._reload()
            self.app.notify("Refreshed network status")
        elif bid == "btn-modes":
            self.app.push_screen("netmodes")

    def action_back(self) -> None:
        self.app.pop_screen()
