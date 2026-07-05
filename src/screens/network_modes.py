# CyberDeckOS — Network Modes Screen

"""Pick a network mode and launch it: Wi-Fi hotspot, wired share, or an inline
transparent bridge (sniff / MITM) across the deck's two ethernet ports."""

from __future__ import annotations

import shlex

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Static

from ..services import network_modes as nm
from ..widgets.setting_row import CycleRow
from ._base import DeckScreen
from .terminal import TerminalScreen

_MODE_CHOICES = [nm.MODE_LABELS[m] for m in nm.MODES]
_LABEL_TO_MODE = {v: k for k, v in nm.MODE_LABELS.items()}


class NetworkModesScreen(DeckScreen):
    """Configure + start a network mode across the two ethernet ports + Wi-Fi."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    NetworkModesScreen { layout: vertical; }
    NetworkModesScreen #nm-header {
        height: auto; content-align: left middle; color: $text;
        background: $surface; padding: $deck-pad-x; border-bottom: solid $border;
    }
    NetworkModesScreen #nm-scroll { width: 100%; height: 1fr; padding: $deck-pad-x; }
    NetworkModesScreen .info { height: auto; color: $text-muted; padding: 1 0 0 0; }
    NetworkModesScreen .section { height: auto; color: $primary; text-style: bold; padding: 1 0 0 0; }
    NetworkModesScreen #nm-footer {
        height: auto; align: center middle; border-top: solid $border;
    }
    NetworkModesScreen #nm-footer Button { min-height: $deck-touch; margin: 0 $deck-gap; }
    """

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._eths = nm.list_ethernet_ifaces() or ["(none)"]
        self._wifis = nm.list_wifi_ifaces() or ["(none)"]
        self.mode = nm.MODES[0]
        self.wlan = self._wifis[0]
        self.eth_a = self._eths[0]
        self.eth_b = self._eths[1] if len(self._eths) > 1 else self._eths[0]

    def compose_content(self) -> ComposeResult:
        yield Static("📡  Network Modes", id="nm-header")
        with VerticalScroll(id="nm-scroll"):
            yield Static(
                f"Ethernet: {', '.join(self._eths)}   Wi-Fi: {', '.join(self._wifis)}\n"
                f"Status: {nm.current_status()}",
                classes="info",
            )
            yield Static("── Mode ──", classes="section")
            yield CycleRow("mode", "Mode", _MODE_CHOICES, nm.MODE_LABELS[self.mode])
            yield Static("── Interfaces ──", classes="section")
            yield CycleRow("wlan", "Wi-Fi (hotspot)", self._wifis, self.wlan)
            yield CycleRow("eth_a", "Eth A (share/bridge)", self._eths, self.eth_a)
            yield CycleRow("eth_b", "Eth B (bridge)", self._eths, self.eth_b)
            yield Static(
                f"Hotspot SSID '{nm.SSID_DEFAULT}' / pass '{nm.PASS_DEFAULT}'. "
                "Bridge = inline tap (no IP, transparent pass-through).",
                classes="info",
            )
        with Horizontal(id="nm-footer", classes="deck-footer"):
            yield Button("Start", id="btn-start", variant="success")
            yield Button("Stop", id="btn-stop", variant="error")
            yield Button("Back", id="btn-back")

    def on_cycle_row_changed(self, event: CycleRow.Changed) -> None:
        if event.field == "mode":
            self.mode = _LABEL_TO_MODE.get(event.value, "off")
        elif event.field == "wlan":
            self.wlan = event.value
        elif event.field == "eth_a":
            self.eth_a = event.value
        elif event.field == "eth_b":
            self.eth_b = event.value

    def _run(self, script: str) -> None:
        self.app.push_screen(TerminalScreen(command=f"bash -c {shlex.quote(script)}"))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-back":
            self.action_back()
        elif event.button.id == "btn-stop":
            self._run(nm.stop_script())
        elif event.button.id == "btn-start":
            if "(none)" in (self.eth_a, self.eth_b, self.wlan) and self.mode != "off":
                # Guard obviously-impossible launches on a dev box.
                need_eth = self.mode in ("share", "bridge-sniff", "bridge-mitm")
                need_wifi = self.mode == "hotspot"
                if (need_eth and self.eth_a == "(none)") or (need_wifi and self.wlan == "(none)"):
                    self.app.notify("Required interface not present", severity="warning")
                    return
            script = nm.build_script(
                self.mode,
                wlan=self.wlan,
                eth_a=self.eth_a,
                eth_b=self.eth_b,
                uplink_lan=self.eth_a,
            )
            self._run(script)

    def action_back(self) -> None:
        self.app.pop_screen()
