# CyberDeckOS — Welcome / How-To Screen

"""First-run onboarding: what this is and how to drive it from the controller."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Static

from ._base import DeckScreen

_HELP = """\
[b]Welcome to CyberDeckOS[/b]

A pocket pentesting & security tool — a launcher for the utilities on this
device. Drive it by touch (tap to select, swipe to scroll or go back) or the
attached controller.

Browse [b]Explore[/b] and tap any tool; if it isn't installed yet you'll be
offered to fetch just that one, then it runs.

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
  A tool that isn't installed shows a dimmed [dim]·get[/] badge — tap it to fetch
  just that one (apt / pipx / go), then it runs. Each Explore section has a
  [b]Get all[/b] in its corner to fetch that whole category.

Press [b]B[/b] / Esc (or the Back button) to return to the menu.
"""


class WelcomeScreen(DeckScreen):
    """Scrollable how-to-use guide."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    WelcomeScreen { layout: vertical; }
    WelcomeScreen #welcome-header {
        height: auto;
        content-align: left middle;
        color: $text;
        background: $surface;
        padding: $deck-pad-x;
        border-bottom: solid $border;
    }
    WelcomeScreen #welcome-scroll { width: 100%; height: 1fr; padding: $deck-pad-x; }
    WelcomeScreen #welcome-body { height: auto; }
    /* Slim footer strip: just Back, tucked bottom-right. Tools are installed
       from Explore — per tool, or per section from that category's footer. */
    WelcomeScreen #welcome-footer {
        height: auto;
        align: right middle;
        border-top: solid $border;
        padding: $deck-pad-x;
    }
    WelcomeScreen #welcome-footer Button { margin: 0 $deck-gap; }
    """

    def compose_content(self) -> ComposeResult:
        yield Static("👋  Get Started", id="welcome-header")
        with VerticalScroll(id="welcome-scroll"):
            yield Static(_HELP, id="welcome-body", markup=True)
        with Horizontal(id="welcome-footer", classes="deck-footer"):
            yield Button("Back", id="btn-back")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-back":
            self.action_back()

    def action_back(self) -> None:
        self.app.pop_screen()
