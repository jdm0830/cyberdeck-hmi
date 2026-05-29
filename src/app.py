# CyberDeckOS — Application Entry

"""Textual App subclass and screen wiring."""

from __future__ import annotations

import logging

from textual.app import App

from .config import load_config
from .models import Config
from .theme import generate_tcss

logger = logging.getLogger(__name__)


class CyberDeckApp(App):
    """Main CyberDeckOS Textual application.

    Manages the screen stack: Loader → Login → Menu → (Confirm|Terminal).
    """

    BINDINGS = [
        ("ctrl+q", "quit", "Quit"),
    ]

    def __init__(self, config_path: str, windowed: bool = False) -> None:
        self.config_path = config_path
        self.windowed = windowed
        self.cfg: Config | None = None
        super().__init__()

    def on_mount(self) -> None:
        """Load configuration and apply theme on mount."""
        try:
            self.cfg = load_config(self.config_path)
        except FileNotFoundError:
            logger.warning("Config file not found at %s; using defaults", self.config_path)
            self.cfg = Config()
        except Exception:
            logger.exception("Failed to load config; using defaults")
            self.cfg = Config()

        # Apply generated CSS
        tcss = generate_tcss(self.cfg.theme)
        self.stylesheet.parse(tcss)
        self.stylesheet.update()

        self.title = self.cfg.meta.get("name", "CyberDeckOS")

        # TODO: push actual LoaderScreen
        if not self.windowed:
            self.push_screen("_dummy")  # placeholder until screens exist
        else:
            self.push_screen("_dummy")

    def action_quit(self) -> None:
        """Graceful exit handler."""
        self.exit()
