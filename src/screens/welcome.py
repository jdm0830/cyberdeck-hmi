# CyberDeckOS — Welcome / How-To Screen

"""First-run onboarding: what this is and how to drive it from the controller."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Static

from ._base import DeckScreen

_HELP = """\
[b]Welcome to CyberDeckOS[/b]

A pocket hacking deck — a Flipper-style launcher for the tools on this device,
driven entirely by the ESP32-C3 controller (joystick, 7 buttons, a knob).

[b $accent]Controls[/]
  • [b]Joystick[/b]  move around the menus (up / down / left / right)
  • [b]A[/b]         select  (Enter)
  • [b]B[/b]         back    (Esc)
  • [b]Knob[/b]      scroll long lists / adjust sliders
  • [b]S1–S4[/b]     shortcut keys (remap them under Settings ▸ Input Device)

[b $accent]Main menu[/]
  • [b]Get Started[/b]  this guide
  • [b]Explore[/b]      radio, networking, Wi-Fi, Bluetooth, pentest & system tools
  • [b]Settings[/b]     system info, display brightness, controller remapping
  • [b]Power[/b]        reboot / shut down

[b $accent]Tip[/]
  Tools launch in a full-screen terminal; press [b]Ctrl-C[/b] or quit the tool to
  return here. Dangerous actions ask for confirmation first.
  Tools that aren't installed show greyed-out [dim]·n/a[/] — tap [b]Install Tools[/b]
  below to fetch them via apt.

Press [b]B[/b] / Esc (or the Back button) to return to the menu.
"""


class WelcomeScreen(DeckScreen):
    """Static, scrollable how-to-use guide."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    WelcomeScreen { layout: vertical; }
    WelcomeScreen #welcome-header {
        height: auto;
        content-align: left middle;
        color: $text;
        background: $surface;
        padding: 0 1;
        border-bottom: solid $border;
    }
    WelcomeScreen #welcome-scroll { width: 100%; height: 1fr; padding: 0 1; }
    WelcomeScreen #welcome-body { height: auto; }
    WelcomeScreen #welcome-footer {
        height: auto;
        align: center middle;
        border-top: solid $border;
    }
    WelcomeScreen #welcome-footer Button { min-height: 3; margin: 0 1; }
    """

    def compose_content(self) -> ComposeResult:
        yield Static("👋  Get Started", id="welcome-header")
        with VerticalScroll(id="welcome-scroll"):
            yield Static(_HELP, id="welcome-body", markup=True)
        with Horizontal(id="welcome-footer"):
            yield Button("Install Tools", id="btn-install-tools", variant="success")
            yield Button("Back", id="btn-back")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-install-tools":
            self.app.push_screen("install")
        elif event.button.id == "btn-back":
            self.action_back()

    def action_back(self) -> None:
        self.app.pop_screen()
