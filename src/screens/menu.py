# CyberDeckOS — Menu Screen

"""The main menu viewer and launcher — the heart of the TUI."""

from __future__ import annotations

import contextlib
import logging

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.css.query import NoMatches
from textual.reactive import reactive
from textual.widgets import Button

from ..models import Config, MenuItem
from ..services.process_runner import ProcessRunner
from ..toolkit import build_explore
from ..widgets.menu_button import Breadcrumb
from ..widgets.menu_grid import MenuGrid
from ._base import DeckScreen
from .confirm import ConfirmScreen
from .terminal import TerminalScreen

logger = logging.getLogger(__name__)


def _cmd(item_id: str, label: str, exec_: str, *, terminal: bool = True, **kw) -> MenuItem:
    return MenuItem(id=item_id, label=label, type="command", exec=exec_, terminal=terminal, **kw)


def _sub(item_id: str, label: str, icon: str, items: list[MenuItem]) -> MenuItem:
    return MenuItem(id=item_id, label=label, icon=icon, type="submenu", items=items)


def default_main_menu() -> list[MenuItem]:
    """The built-in main menu used when the YAML defines no items.

    Get Started (welcome) → Explore (tools) → Settings → Power.
    """
    return [
        MenuItem(
            id="get-started",
            label="Get Started",
            icon="👋",
            type="internal",
            action="screen:welcome",
        ),
        _sub("explore", "Explore", "🧭", build_explore()),
        MenuItem(
            id="controls", label="Controls", icon="🎛", type="internal", action="screen:controls"
        ),
        MenuItem(
            id="netmodes", label="Net Modes", icon="📡", type="internal", action="screen:netmodes"
        ),
        _sub(
            "settings",
            "Settings",
            "⚙",
            [
                MenuItem(
                    id="sysinfo",
                    label="System Info",
                    icon="📊",
                    type="internal",
                    action="screen:sysinfo",
                ),
                MenuItem(
                    id="battery",
                    label="Battery",
                    icon="🔋",
                    type="internal",
                    action="screen:battery",
                ),
                MenuItem(
                    id="display",
                    label="Display",
                    icon="🔆",
                    type="internal",
                    action="screen:display",
                ),
                MenuItem(
                    id="clock",
                    label="Clock",
                    icon="🕐",
                    type="internal",
                    action="screen:clock",
                ),
                MenuItem(
                    id="theme",
                    label="Theme",
                    icon="🎨",
                    type="internal",
                    action="screen:theme",
                ),
                MenuItem(
                    id="vpn",
                    label="VPN",
                    icon="🔒",
                    type="internal",
                    action="screen:vpn",
                ),
                MenuItem(
                    id="jobs",
                    label="Jobs",
                    icon="🛠",
                    type="internal",
                    action="screen:jobs",
                ),
                MenuItem(
                    id="screensaver",
                    label="Screensaver",
                    icon="🌧",
                    type="internal",
                    action="screen:screensaver",
                ),
                MenuItem(
                    id="input",
                    label="Input Device",
                    icon="🎮",
                    type="internal",
                    action="screen:input",
                ),
                MenuItem(
                    id="install-all",
                    label="Install All Tools",
                    icon="⤓",
                    type="internal",
                    action="install_all",
                ),
            ],
        ),
        _sub(
            "power",
            "Power",
            "⏻",
            [
                _cmd(
                    "reboot",
                    "Reboot",
                    "sudo reboot",
                    terminal=False,
                    confirm=True,
                    confirm_message="Reboot the system?",
                ),
                _cmd(
                    "poweroff",
                    "Power Off",
                    "sudo poweroff",
                    terminal=False,
                    confirm=True,
                    confirm_message="Shut down the system?",
                ),
            ],
        ),
    ]


class MenuScreen(DeckScreen):
    """Hierarchical menu viewer that displays the current level of items.

    Handles navigation into submenus, command dispatch, confirmation
    modals, and back-tracking to parent levels.
    """

    BINDINGS = [("escape", "back", "Back")]

    path: reactive[list[MenuItem]] = reactive([])
    current_items: reactive[list[MenuItem]] = reactive([])

    DEFAULT_CSS = """
    MenuScreen {
        layout: vertical;
    }
    MenuScreen #breadcrumb-bar {
        height: auto;
        content-align: left middle;
        padding: $deck-pad-x;
        color: $text-muted;
    }
    MenuScreen #menu-list {
        width: 100%;
        height: 1fr;
    }
    /* Centre the short-tile grid in the leftover space on the panel — a tidy
       two-column block, not top-piled. A level with more tiles than fit just
       overflows and scrolls. */
    MenuScreen.-compact #menu-list {
        align: center middle;
    }
    /* Thin bottom strip with a small Back tucked bottom-right (Back is also the
       B button / a left-swipe, so it barely needs the room). */
    MenuScreen #back-bar {
        height: 1;
        align: right middle;
        padding: $deck-pad-x;
    }
    MenuScreen #menu-grid Button {
        min-height: $deck-touch;
    }
    """

    def __init__(
        self,
        config: Config | None = None,
        **kwargs,
    ) -> None:
        self.cfg = config
        self._runner = ProcessRunner()
        self._root_items: list[MenuItem] = []
        self._base_columns = config.menu.columns if config else 2
        if config:
            self._root_items = list(config.menu.items)
        super().__init__(**kwargs)
        # Initialise per-instance so the class-level reactive([]) default is
        # never mutated/shared across MenuScreen instances.
        self.path = []
        self.current_items = self._root_items

    def compose_content(self) -> ComposeResult:
        # No title row: the app name is redundant on the panel and costs a line.
        # The breadcrumb is hidden at the root (see _update_breadcrumb) and only
        # appears once you're in a submenu, where the trail actually matters.
        yield Breadcrumb(items=["Home"], id="breadcrumb-bar")
        # Scrolls only on roomy displays; in compact (SPI) mode the theme hides
        # the overflow so the level must fit the screen (submenus stay short).
        with VerticalScroll(id="menu-list"):
            yield MenuGrid(items=self.current_items, columns=self._base_columns, id="menu-grid")
        yield Horizontal(
            # "Get all (N)" — install this category's missing tools. Hidden unless
            # the current level has missing command tools (see _update_section_button).
            Button("Get all", id="btn-get-section"),
            Button("< Back", id="btn-back", disabled=True),
            id="back-bar",
        )

    def on_mount(self) -> None:
        """Sync breadcrumb and back button state."""
        self._update_breadcrumb()
        self._update_back_button()
        self._update_section_button()

    def watch_current_items(self) -> None:
        """When the level changes, re-evaluate the 'Get all' section button."""
        if not self.is_mounted:
            return
        self._update_section_button()

    def _section_missing(self) -> list[MenuItem]:
        """The current level's command tools that aren't installed."""
        from ..utils.paths import is_command_available

        return [
            it
            for it in self.current_items
            if it.type == "command" and it.exec and not is_command_available(it.exec)
        ]

    def _update_section_button(self) -> None:
        """Show 'Get all (N)' in the corner only when this level has missing tools."""
        with contextlib.suppress(NoMatches):
            btn = self.query_one("#btn-get-section", Button)
            missing = self._section_missing()
            btn.display = bool(missing)
            if missing:
                btn.label = f"Get all ({len(missing)})"

    def _on_density_change(self, compact: bool) -> None:
        """Flex the grid wider on roomy displays; keep the configured count when compact."""
        try:
            grid = self.query_one("#menu-grid", MenuGrid)
        except NoMatches:
            return
        if compact:
            grid.columns = self._base_columns
        else:
            # ~28 cells per button reads comfortably; clamp to a sane range so a
            # huge display doesn't shrink buttons to slivers.
            grid.columns = max(self._base_columns, min(6, max(1, self.size.width // 28)))

    def watch_path(self) -> None:
        """Update breadcrumb and items whenever path changes."""
        # Reactive assignment can fire before compose/mount (e.g. the __init__
        # initialisation); the widgets queried below don't exist yet then, and
        # on_mount performs the initial sync explicitly.
        if not self.is_mounted:
            return
        self._update_breadcrumb()
        self._update_back_button()

    def _update_breadcrumb(self) -> None:
        """Synchronise the breadcrumb widget with the current path.

        Hidden at the root (it would only read "Home"), shown once you descend so
        the trail — Home > Tools > … — earns its line.
        """
        crumb_labels = ["Home"]
        for item in self.path:
            crumb_labels.append(item.label)
        breadcrumb = self.query_one("#breadcrumb-bar", Breadcrumb)
        breadcrumb.items = crumb_labels
        breadcrumb.display = len(self.path) > 0

    def _update_back_button(self) -> None:
        """Enable/disable the Back button based on depth."""
        back_btn = self.query_one("#btn-back", Button)
        back_btn.disabled = len(self.path) == 0

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle navigation and command dispatch."""
        button_id = event.button.id
        if button_id == "btn-back":
            self._navigate_back()
            return
        if button_id == "btn-get-section":
            self._install_section()
            return

        if not button_id or not button_id.startswith("menu-btn-"):
            return

        item_id = button_id[len("menu-btn-") :]
        item = self._find_item_by_id(item_id, self.current_items)
        if item is None:
            return

        if item.type == "submenu":
            self._navigate_into(item)
        elif item.type == "command":
            self._launch_command(item)
        elif item.type == "internal":
            self._handle_internal(item)

    def _find_item_by_id(self, item_id: str, items: list[MenuItem]) -> MenuItem | None:
        """Find a :class:`MenuItem` by its ``id``."""
        for it in items:
            if it.id == item_id:
                return it
        return None

    def _navigate_into(self, item: MenuItem) -> None:
        """Push into a submenu."""
        # Reassign (not .append) so the reactive watcher fires and updates the
        # breadcrumb / back button.
        self.path = [*self.path, item]
        self.current_items = list(item.items)
        grid = self.query_one("#menu-grid", MenuGrid)
        grid.items = self.current_items

    def _navigate_back(self) -> None:
        """Step up one menu level."""
        if not self.path:
            return
        self.path = self.path[:-1]
        if self.path:
            parent = self.path[-1]
            self.current_items = list(parent.items)
        else:
            self.current_items = self._root_items
        grid = self.query_one("#menu-grid", MenuGrid)
        grid.items = self.current_items

    def action_back(self) -> None:
        """Back = go up one level (Esc / B button / left-swipe). No-op at root."""
        self._navigate_back()

    def _launch_command(self, item: MenuItem) -> None:
        """Launch a command — installing the tool on demand if it's missing."""
        from ..utils.paths import is_command_available

        # Explore tools ship as data; the binary may not be on this device yet.
        # Rather than a bulk installer, offer to fetch just this one, then run it.
        if item.exec and not is_command_available(item.exec):
            self._offer_install(item)
            return

        if item.confirm:
            self.app.push_screen(
                ConfirmScreen(
                    title=item.label,
                    message=item.confirm_message,
                ),
                callback=lambda ok: self._on_confirm_result(ok, item),
            )
        else:
            self._do_launch(item)

    def _offer_install(self, item: MenuItem) -> None:
        """Confirm, then install just this tool (apt/pipx/go) and run it."""
        from ..services.tool_catalog import install_for
        from ..utils.paths import extract_executable

        binary = extract_executable(item.exec or "") or item.label
        install = install_for(binary)
        self.app.push_screen(
            ConfirmScreen(
                title=f"Install {binary}?",
                message=(
                    f"{binary} isn't installed yet.\n\n"
                    f"Fetch it now via {install.kind} ({install.spec}) and run it?"
                ),
            ),
            callback=lambda ok: self._install_tool(ok, item, install),
        )

    def _install_tool(self, ok: bool, item: MenuItem, install) -> None:
        """Run the single-tool install in a terminal, then re-check + launch."""
        if not ok:
            return
        from ..services.tool_catalog import build_install_script

        self.app.push_screen(
            TerminalScreen(command=build_install_script([install])),
            callback=lambda _result=None: self._after_install(item),
        )

    def _after_install(self, item: MenuItem) -> None:
        """Refresh availability badges; launch the tool if it's now present."""
        from ..utils.paths import is_command_available

        self._refresh_badges()
        if is_command_available(item.exec or ""):
            self._show_toast(f"Installed {item.label}")
            self._do_launch(item)
        else:
            self._show_toast(
                f"{item.label} still missing — check the install log", severity="warning"
            )

    # -- bulk installs: this section (Get all) + everything (Settings) --------- #

    def _install_section(self) -> None:
        """Install every missing tool in the current category (the 'Get all' button)."""
        from ..services.tool_catalog import install_for
        from ..utils.paths import extract_executable

        installs = []
        for it in self._section_missing():
            exe = extract_executable(it.exec or "")
            if exe:
                installs.append(install_for(exe))
        self._confirm_and_install(installs, "Install this section?")

    def _install_all_tools(self) -> None:
        """Install every missing tool across the whole toolkit (slow — under Options)."""
        from ..services.tool_catalog import catalog_from_items
        from ..toolkit import build_explore

        groups = catalog_from_items(build_explore())
        installs = [e.install for _cat, entries in groups for e in entries if not e.installed]
        self._confirm_and_install(installs, "Install ALL tools? (slow)")

    def _confirm_and_install(self, installs: list, title: str) -> None:
        """Shared: confirm a batch of installs, then run them in one terminal."""
        if not installs:
            self._show_toast("All tools already installed ✓")
            return
        self.app.push_screen(
            ConfirmScreen(
                title=title,
                message=f"Fetch {len(installs)} tool(s) in a terminal? This can take a while.",
            ),
            callback=lambda ok: self._run_installs(ok, installs),
        )

    def _run_installs(self, ok: bool, installs: list) -> None:
        if not ok:
            return
        from ..services.tool_catalog import build_install_script

        self.app.push_screen(
            TerminalScreen(command=build_install_script(installs)),
            callback=lambda _result=None: self._refresh_badges(),
        )

    def _refresh_badges(self) -> None:
        """Re-evaluate ·get badges + the section button after any install."""
        with contextlib.suppress(NoMatches):
            grid = self.query_one("#menu-grid", MenuGrid)
            grid.items = list(self.current_items)
        self._update_section_button()

    def _on_confirm_result(self, ok: bool, item: MenuItem) -> None:
        """Execute the command if the user confirmed."""
        if ok:
            self._do_launch(item)

    def _do_launch(self, item: MenuItem) -> None:
        """Perform the actual process launch."""
        if not item.exec:
            self._show_toast(f"No command configured for: {item.label}", severity="warning")
            return
        if item.terminal:
            self.app.push_screen(
                TerminalScreen(
                    command=item.exec,
                    working_directory=item.working_directory,
                    env=item.env,
                    detach=item.background,
                ),
            )
        elif item.background:
            # Launch detached, register it in the Jobs tray, return to menu.
            self.run_worker(self._launch_detached(item), exclusive=False)
            self._show_toast(f"Started: {item.label}")
        else:
            # Capture-output mode.
            self.run_worker(self._run_command_async(item), exclusive=False)

    async def _launch_detached(self, item: MenuItem) -> None:
        """Spawn a detached process and record it in the Jobs registry."""
        from ..services.jobs import registry

        proc = await self._runner.run_detached(
            item.exec,
            working_directory=item.working_directory,
            env=item.env,
        )
        registry.register(item.label, proc.pid)

    async def _run_command_async(self, item: MenuItem) -> None:
        """Run a command in background-pipe mode and show result."""
        assert item.exec  # guarded by _do_launch
        try:
            result = await self._runner.run(
                item.exec,
                working_directory=item.working_directory,
                env=item.env,
            )
        except (ValueError, FileNotFoundError, OSError) as exc:
            self._show_toast(f"Error: {item.label}: {exc}", severity="error")
            return
        if result.returncode == 0:
            self._show_toast(f"Completed: {item.label}")
        else:
            self._show_toast(
                f"Failed ({result.returncode}): {item.label}",
                severity="error",
            )

    def _handle_internal(self, item: MenuItem) -> None:
        """Handle internal menu actions."""
        action = item.action or ""
        if action.startswith("screen:"):
            # Generic: push a registered screen by name (welcome/sysinfo/display/input).
            self.app.push_screen(action.split(":", 1)[1])
        elif action == "install_all":
            self._install_all_tools()
        elif action == "reload_config":
            # Hot-reload is driven by the app's config watcher; trigger an
            # immediate re-apply if the app exposes it.
            reload_fn = getattr(self.app, "_reload_now", None)
            self._show_toast("Config reload requested")
            if callable(reload_fn):
                reload_fn()
        elif action == "logout":
            # Replace the stack with login rather than stacking on top of menu.
            self.app.switch_screen("login")
        else:
            self._show_toast(f"Unknown action: {action}", severity="warning")

    def _show_toast(self, message: str, severity: str = "info") -> None:
        """Show a notification. Uses the app-level overlay so it is visible
        even when a modal (Confirm/Terminal) is on top of the menu."""
        self.app.notify(message, severity="information" if severity == "info" else severity)
