# CyberDeckOS — VPN / Tailscale Screen

"""Show the tailscale connection state + tailnet IP, with Connect / Disconnect.

Connect (``sudo tailscale up``) and Disconnect (``sudo tailscale down``) are run
through a pushed :class:`TerminalScreen` so the user can see CLI output / answer
any auth prompt; afterwards the screen reloads its status. Refresh re-reads
``tailscale status`` on demand. When the binary is absent the controls disable
and a "tailscale not installed" note is shown instead of crashing.
"""

from __future__ import annotations

import contextlib

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.css.query import NoMatches
from textual.widgets import Button, Static

from ..services import vpn
from ._base import DeckScreen
from .terminal import TerminalScreen


class VpnScreen(DeckScreen):
    """Tailscale VPN controls backed by the ``tailscale`` CLI."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    VpnScreen { layout: vertical; }
    VpnScreen #vpn-header {
        height: auto;
        content-align: left middle;
        color: $text;
        background: $surface;
        padding: $deck-pad-x;
        border-bottom: solid $border;
    }
    VpnScreen #vpn-scroll { width: 100%; height: 1fr; padding: $deck-pad-x; }
    VpnScreen #vpn-body { height: auto; }
    VpnScreen .info { height: auto; color: $text-muted; padding: 1 0; }
    VpnScreen #vpn-footer {
        height: auto;
        align: center middle;
        border-top: solid $border;
    }
    VpnScreen #vpn-footer Button { min-height: $deck-touch; margin: 0 $deck-gap; }
    """

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._status: vpn.VpnStatus | None = None

    def compose_content(self) -> ComposeResult:
        yield Static("🔒  VPN", id="vpn-header")
        with VerticalScroll(id="vpn-scroll"):
            yield Static("Reading tailscale status…", id="vpn-body", markup=True)
        with Horizontal(id="vpn-footer", classes="deck-footer"):
            # One state-aware toggle (Connect when down / Disconnect when up)
            # rather than both — three footer buttons fit the panel and leave
            # room for Back, and we never offer Disconnect while already stopped.
            yield Button("Connect", id="btn-toggle", variant="success")
            yield Button("Refresh", id="btn-refresh")
            yield Button("Back", id="btn-back")

    def on_mount(self) -> None:
        self._reload()

    def _reload(self) -> None:
        self._status = vpn.read_status()
        with contextlib.suppress(NoMatches):
            self.query_one("#vpn-body", Static).update(self._render_body())
        self._sync_buttons()

    def _render_body(self) -> str:
        st = self._status
        if st is None:
            return "Reading tailscale status…"
        if not st.available:
            note = st.note or "tailscale not installed"
            return (
                "[b $error]tailscale not available[/]\n\n"
                f"{note}\n\n"
                "Install tailscale on the deck to enable VPN controls."
            )

        glyph = "🟢" if st.connected else "⚪"
        lines = [f"[b $accent]State[/]  {glyph} {st.backend_state}"]
        if st.hostname:
            lines.append(f"[b]Host[/b]   {st.hostname}")
        lines.append(f"[b]IP[/b]     {st.self_ip or '—'}")
        lines.append("")
        if st.connected:
            lines.append("[$success]Connected to the tailnet.[/]")
        else:
            lines.append("[$text-muted]Not connected. Use Connect to bring the link up.[/]")
        return "\n".join(lines)

    def _sync_buttons(self) -> None:
        st = self._status
        available = bool(st and st.available)
        connected = bool(st and st.connected)
        with contextlib.suppress(NoMatches):
            toggle = self.query_one("#btn-toggle", Button)
            toggle.label = "Disconnect" if connected else "Connect"
            toggle.variant = "error" if connected else "success"
            toggle.disabled = not available

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-back":
            self.action_back()
        elif bid == "btn-refresh":
            self._reload()
            self.app.notify("Refreshed tailscale status")
        elif bid == "btn-toggle":
            connected = bool(self._status and self._status.connected)
            self._run(vpn.DOWN_COMMAND if connected else vpn.UP_COMMAND)

    def _run(self, command: str) -> None:
        if not (self._status and self._status.available):
            self.app.notify("tailscale not installed", severity="error")
            return
        self.app.push_screen(TerminalScreen(command), self._after_command)

    def _after_command(self, _result: object = None) -> None:
        # The terminal screen has popped; re-read state now the command is done.
        self._reload()

    def action_back(self) -> None:
        self.app.pop_screen()
