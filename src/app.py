# CyberDeckOS — Application Entry

"""Textual App subclass and screen wiring."""

from __future__ import annotations

import logging

from textual.app import App

from .config import load_config, watch_config
from .models import Config
from .theme import generate_tcss

logger = logging.getLogger(__name__)


class CyberDeckApp(App):
    """Main CyberDeckOS Textual application.

    Manages the screen stack: Loader -> Login -> Menu -> (Confirm|Terminal).
    """

    BINDINGS = [
        ("ctrl+q", "quit", "Quit"),
    ]

    CSS_PATH = None  # We inject CSS programmatically

    def __init__(self, config_path: str, windowed: bool = False) -> None:
        self.config_path = config_path
        self.windowed = windowed
        self.cfg: Config | None = None
        # Current layout density; drives the $deck-* CSS tokens (see src/layout.py).
        # None until first sized, so the first on_resize always applies tokens.
        self._compact: bool | None = None
        # User preferences (clock, …) — read by the status bar; defaults until mount.
        from .services.prefs import Preferences

        self.prefs: Preferences = Preferences()
        self._swipe_start: tuple[int, int] | None = None
        super().__init__()

    def on_mount(self) -> None:
        """Load configuration, apply theme, and push the loader screen."""
        try:
            self.cfg = load_config(self.config_path)
        except FileNotFoundError:
            logger.warning("Config file not found at %s; using defaults", self.config_path)
            self.cfg = Config()
        except Exception:
            logger.exception("Failed to load config; using defaults")
            self.cfg = Config()

        from .services.prefs import PrefsStore

        self.prefs = PrefsStore().load()

        # Re-apply the saved theme choice onto cfg.theme before generating CSS.
        try:
            from .services.theme_prefs import ThemeStore, apply_choice

            apply_choice(self.cfg.theme, ThemeStore().load())
        except Exception:
            logger.exception("Failed to apply saved theme")

        self._apply_theme()
        self.title = self.cfg.meta.get("name", "CyberDeckOS")

        # Register all screens
        self.install_screen(self._make_loader_screen(), name="loader")
        self.install_screen(self._make_login_screen(), name="login")
        self.install_screen(self._make_menu_screen(), name="menu")
        # Internal-action screens (pushed via menu items with action "screen:NAME").
        from .screens.clock_settings import ClockSettingsScreen
        from .screens.control_center import ControlCenterScreen
        from .screens.display import DisplayScreen
        from .screens.install_wizard import InstallWizardScreen
        from .screens.jobs_screen import JobsScreen
        from .screens.network import NetworkScreen
        from .screens.network_modes import NetworkModesScreen
        from .screens.power_screen import BatteryScreen
        from .screens.screensaver import ScreenSaverScreen
        from .screens.settings import SettingsScreen
        from .screens.system_info import SystemInfoScreen
        from .screens.theme_screen import ThemeScreen
        from .screens.vpn_screen import VpnScreen
        from .screens.welcome import WelcomeScreen

        self.install_screen(WelcomeScreen(), name="welcome")
        self.install_screen(InstallWizardScreen(), name="install")
        self.install_screen(SystemInfoScreen(), name="sysinfo")
        self.install_screen(BatteryScreen(), name="battery")
        self.install_screen(DisplayScreen(), name="display")
        self.install_screen(ClockSettingsScreen(), name="clock")
        self.install_screen(ThemeScreen(), name="theme")
        self.install_screen(VpnScreen(), name="vpn")
        self.install_screen(JobsScreen(), name="jobs")
        self.install_screen(ScreenSaverScreen(), name="screensaver")
        self.install_screen(ControlCenterScreen(), name="controls")
        self.install_screen(NetworkModesScreen(), name="netmodes")
        self.install_screen(NetworkScreen(), name="network")
        self.install_screen(SettingsScreen(), name="input")  # ESP32 input editor

        # Watch the config file for live changes (auto-cancelled on app exit).
        self.run_worker(
            watch_config(self.config_path, self._on_config_reload),
            name="config-watcher",
            exclusive=False,
        )

        # Dim + show the screensaver after a period of inactivity.
        from .services.backlight import discover
        from .services.idle_watcher import IdleWatcher

        self._idle = IdleWatcher(
            self,
            screen_name="screensaver",
            idle_seconds=120,
            backlight=discover(),
            dim_percent=10,
        )
        self._idle.start()

        # Push the loader as the first screen
        self.push_screen("loader")

    def get_css_variables(self) -> dict[str, str]:
        """Merge the layout design tokens into the CSS variable namespace.

        Available to every stylesheet — the generated theme and every widget's
        DEFAULT_CSS — so all components size from the same $deck-* reference.
        """
        from . import layout

        variables = super().get_css_variables()
        compact = self._compact if self._compact is not None else True
        variables.update(layout.tokens(compact))
        return variables

    def on_resize(self, event) -> None:
        """Re-flow the whole UI when the terminal crosses the density breakpoint."""
        from . import layout

        compact = layout.is_compact(event.size.width, event.size.height)
        if compact != self._compact:
            self._compact = compact
            # Re-emit $deck-* tokens at the new density and restyle everything.
            self.refresh_css()

    def on_key(self, event) -> None:
        if getattr(self, "_idle", None) is not None:
            self._idle.poke()

    def on_mouse_down(self, event) -> None:
        if getattr(self, "_idle", None) is not None:
            self._idle.poke()
        self._swipe_start = (event.screen_x, event.screen_y)

    def on_mouse_up(self, event) -> None:
        # Left-swipe = Back (resistive touchscreen). Taps still click normally —
        # this only fires on a clear, horizontally-dominant leftward drag.
        start = getattr(self, "_swipe_start", None)
        self._swipe_start = None
        if start is None:
            return
        dx = event.screen_x - start[0]
        dy = event.screen_y - start[1]
        if dx <= -8 and abs(dx) >= 2 * abs(dy):
            self._go_back()

    def _go_back(self) -> None:
        back = getattr(self.screen, "action_back", None)
        if callable(back):
            try:
                back()
            except Exception:
                logger.debug("swipe-back failed", exc_info=True)

    def _apply_theme(self) -> None:
        """(Re)generate and apply the theme CSS from the current config."""
        tcss = generate_tcss(self.cfg.theme)
        self.stylesheet.add_source(tcss, read_from=None, is_default_css=False)
        self.stylesheet.reparse()
        self.stylesheet.update(self)

    def _login_required(self) -> bool:
        """Whether the auth flow should run before the menu is shown."""
        login = self.cfg.login if self.cfg else None
        return bool(login and login.enabled and login.method != "none")

    def _reload_now(self) -> None:
        """Re-read the config file on demand (menu 'reload_config' action)."""
        try:
            self._on_config_reload(load_config(self.config_path))
        except Exception:
            logger.exception("Manual config reload failed")
            self.notify("Config reload failed", severity="error")

    def _on_config_reload(self, new_config: Config) -> None:
        """Apply a hot-reloaded configuration: refresh theme and notify."""
        self.cfg = new_config
        try:
            self._apply_theme()
            self.title = new_config.meta.get("name", "CyberDeckOS")
            self.notify("Configuration reloaded")
        except Exception:
            logger.exception("Failed to apply reloaded config")

    def _make_loader_screen(self):
        """Factory for LoaderScreen from config."""
        from .screens.loader import LoaderScreen

        # Skip login entirely when it is disabled or method is "none".
        next_screen = "login" if self._login_required() else "menu"
        cfg_splash = self.cfg.boot.splash if self.cfg else None
        if cfg_splash:
            return LoaderScreen(
                duration_ms=cfg_splash.duration_ms,
                logo_text=cfg_splash.logo_text,
                logo_subtext=cfg_splash.logo_subtext,
                ascii_art_file=cfg_splash.ascii_art_file,
                spinner=cfg_splash.spinner,
                next_screen=next_screen,
            )
        return LoaderScreen(next_screen=next_screen)

    def _make_login_screen(self):
        """Factory for LoginScreen from config."""
        from .screens.login import LoginScreen

        cfg_login = self.cfg.login if self.cfg else None
        if cfg_login:
            return LoginScreen(
                method=cfg_login.method,
                pin_length=cfg_login.pin_length,
                max_attempts=cfg_login.max_attempts,
                lockout_duration_seconds=cfg_login.lockout_duration_seconds,
                allow_password_fallback=cfg_login.allow_password_fallback,
            )
        return LoginScreen()

    def _make_menu_screen(self):
        """Factory for MenuScreen from config.

        When the YAML supplies no menu items, fall back to the built-in main
        menu (Get Started / Settings / Power) so the deck is usable out of box.
        """
        from .screens.menu import MenuScreen, default_main_menu

        cfg = self.cfg
        if cfg is not None and not cfg.menu.items:
            cfg.menu.items = default_main_menu()
        return MenuScreen(config=cfg)

    # Screens the status-bar segments link to (see StatusBar / [@click=app.open]).
    _STATUS_TARGETS = {"battery", "network", "jobs", "clock"}

    def action_open(self, screen: str) -> None:
        """Open a status-bar detail screen, unless we're already on it."""
        if screen not in self._STATUS_TARGETS:
            return
        current = getattr(self.screen, "name", None)
        if current == screen:
            return
        try:
            self.push_screen(screen)
        except Exception:
            logger.debug("status-bar open(%s) failed", screen, exc_info=True)

    def action_quit(self) -> None:
        """Graceful exit handler."""
        self.exit()
