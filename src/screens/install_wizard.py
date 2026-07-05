# CyberDeckOS — Install Wizard

"""Install the Explore tools that aren't present yet.

Lists every tool by category with its install status and install *method* — pipx
or ``go install`` (both track upstream git) where available, apt otherwise, since
the distro repos are flaky. Missing tools get an ``install / skip`` toggle
(pre-set to install); confirming runs one method-grouped, self-bootstrapping
script in a full-screen terminal.
"""

from __future__ import annotations

import shlex

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Static

from ..models import MenuItem
from ..services.tool_catalog import Install, build_install_script, catalog_from_items
from ..widgets.setting_row import CycleRow
from ._base import DeckScreen
from .terminal import TerminalScreen


def _explore_categories() -> list[MenuItem]:
    from .menu import default_main_menu

    for item in default_main_menu():
        if item.id == "explore":
            return item.items
    return []


class InstallWizardScreen(DeckScreen):
    """Pick missing tools and apt-get install them."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    InstallWizardScreen { layout: vertical; }
    InstallWizardScreen #iw-header {
        height: auto;
        content-align: left middle;
        color: $text;
        background: $surface;
        padding: $deck-pad-x;
        border-bottom: solid $border;
    }
    InstallWizardScreen #iw-scroll { width: 100%; height: 1fr; padding: $deck-pad-x; }
    InstallWizardScreen .section { height: auto; color: $primary; text-style: bold; padding: 1 0 0 0; }
    InstallWizardScreen .installed { height: auto; color: $success; }
    InstallWizardScreen .note { height: auto; color: $text-muted; padding: 1 0; }
    InstallWizardScreen #iw-footer {
        height: auto;
        align: center middle;
        border-top: solid $border;
    }
    InstallWizardScreen #iw-footer Button { min-height: $deck-touch; margin: 0 $deck-gap; }
    """

    def __init__(self, items: list[MenuItem] | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        self._catalog = catalog_from_items(items if items is not None else _explore_categories())
        self._missing = sum(1 for _, tools in self._catalog for t in tools if not t.installed)
        # field "tool:<binary>" -> Install, so we can group selections by method.
        self._installs: dict[str, Install] = {
            t.binary: t.install for _, tools in self._catalog for t in tools if not t.installed
        }

    def compose_content(self) -> ComposeResult:
        yield Static("🧰  Install Tools", id="iw-header")
        with VerticalScroll(id="iw-scroll"):
            if self._missing == 0:
                yield Static("All Explore tools are installed. ✓", classes="note")
            else:
                yield Static(
                    f"{self._missing} tool(s) not installed. "
                    "Prefers pipx/go over apt where available.",
                    classes="note",
                )
            for category, tools in self._catalog:
                yield Static(f"── {category} ──", classes="section")
                for tool in tools:
                    if tool.installed:
                        yield Static(f"✓ {tool.label}  ({tool.binary})", classes="installed")
                    else:
                        yield CycleRow(
                            f"tool:{tool.binary}",
                            f"{tool.label}  [{tool.install.kind}]",
                            ["install", "skip"],
                            "install",
                        )
        with Horizontal(id="iw-footer", classes="deck-footer"):
            if self._missing:
                yield Button("Install Selected", id="btn-install", variant="success")
            yield Button("Back", id="btn-back")

    def _selected_installs(self) -> list[Install]:
        out: list[Install] = []
        for row in self.query(CycleRow):
            if row.value == "install" and row.field.startswith("tool:"):
                binary = row.field.split(":", 1)[1]
                inst = self._installs.get(binary)
                if inst and inst not in out:
                    out.append(inst)
        return out

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-back":
            self.action_back()
        elif event.button.id == "btn-install":
            self._install()

    def _install(self) -> None:
        installs = self._selected_installs()
        if not installs:
            self.app.notify("Nothing selected to install", severity="warning")
            return
        kinds = ", ".join(sorted({i.kind for i in installs}))
        self.app.notify(f"Installing {len(installs)} tool(s) via {kinds}…")
        script = build_install_script(installs)
        self.app.push_screen(TerminalScreen(command=f"bash -c {shlex.quote(script)}"))

    def action_back(self) -> None:
        self.app.pop_screen()
