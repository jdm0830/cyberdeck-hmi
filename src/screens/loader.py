# CyberDeckOS — Loader Screen

"""Boot splash with ASCII art, branding, and timed auto-transition."""

from __future__ import annotations

from pathlib import Path

from textual.app import ComposeResult
from textual.containers import Center, Vertical
from textual.reactive import reactive
from textual.screen import Screen
from textual.widgets import Label, Static


class LoaderScreen(Screen):
    """Splash / loader screen shown on boot.

    Displays ASCII art, brand text, and a progress indicator.
    Automatically transitions to the login screen after the configured
    minimum duration. Config and theme are loaded in the background
    while the splash is visible.
    """

    BINDINGS = [
        ("space", "skip", "Skip"),
    ]

    progress: reactive[float] = reactive(0.0)
    elapsed_ms: reactive[int] = reactive(0)

    DEFAULT_CSS = """
    LoaderScreen {
        align: center middle;
    }
    LoaderScreen #ascii-container {
        height: auto;
        width: auto;
    }
    LoaderScreen #ascii-art {
        color: $primary;
        text-style: bold;
    }
    LoaderScreen #brand {
        text-align: center;
        color: $text;
        text-style: bold;
    }
    LoaderScreen #version {
        text-align: center;
        color: $text-muted;
    }
    LoaderScreen #status {
        text-align: center;
        color: $text-muted;
        height: auto;
    }
    LoaderScreen #progress-bar {
        width: auto;
        height: 1;
        color: $primary;
    }
    """

    def __init__(
        self,
        duration_ms: int = 2000,
        logo_text: str = "CyberDeckOS",
        logo_subtext: str = "v1.0.0",
        ascii_art_file: str | None = None,
        spinner: bool = True,
        next_screen: str = "login",
        **kwargs,
    ) -> None:
        self.duration_ms = duration_ms
        self.logo_text = logo_text
        self.logo_subtext = logo_subtext
        self.ascii_art_file = ascii_art_file
        self.spinner = spinner
        self.next_screen = next_screen
        self._ascii_content = self._load_ascii_art()
        self._progress_timer = None
        self._finish_timer = None
        self._finished = False
        super().__init__(**kwargs)

    def _load_ascii_art(self) -> str:
        """Read ASCII art from file or return a compact default."""
        if self.ascii_art_file:
            path = Path(self.ascii_art_file)
            if path.is_absolute() and path.exists():
                return path.read_text(encoding="utf-8")
            # Try relative to config / data dirs
            for base in [Path.cwd(), Path.home() / ".config" / "cyberdeck"]:
                candidate = base / self.ascii_art_file
                if candidate.exists():
                    return candidate.read_text(encoding="utf-8")
        return self._default_ascii()

    @staticmethod
    def _default_ascii() -> str:
        return (
            '    .-""""""-.\n'
            "   /          \\\n"
            "  |   OO  OO   |\n"
            "  |     __     |\n"
            "   \\  (____)  /\n"
            "    '-.____.-'\n"
        )

    def compose(self) -> ComposeResult:
        with Vertical():
            with Center(id="ascii-container"):
                yield Static(self._ascii_content, id="ascii-art")
            yield Label(self.logo_text, id="brand")
            yield Label(self.logo_subtext, id="version")
            yield Static("Initializing...", id="status")
            if self.spinner:
                with Center():
                    yield Static("", id="progress-bar")

    # Progress repaint cadence. 250ms (4fps) not 100ms (10fps): on the slow SPI
    # panel every flush is drawn line-by-line, so fewer, coarser steps look far
    # better than a stuttering 10fps bar.
    _TICK_MS = 250

    def on_mount(self) -> None:
        """Start the splash timer and progress animation."""
        self._progress_timer = self.set_interval(self._TICK_MS / 1000, self._tick_progress)
        self._finish_timer = self.set_timer(self.duration_ms / 1000, self._finish)

    def _tick_progress(self) -> None:
        """Advance and repaint the progress bar one tick."""
        self.elapsed_ms += self._TICK_MS
        self.progress = min(1.0, self.elapsed_ms / self.duration_ms)
        # Update progress bar width via CSS content characters
        bar = self.query_one("#progress-bar", Static)
        width = int(self.progress * 30)
        bar.update("█" * width + "░" * (30 - width))
        if self.elapsed_ms >= self.duration_ms:
            self.query_one("#status", Static).update("Ready")

    def _finish(self) -> None:
        """Transition to the next screen (login, or menu if login is disabled)."""
        # Idempotent: action_skip and the duration timer can both fire.
        if self._finished:
            return
        self._finished = True
        if self._progress_timer is not None:
            self._progress_timer.stop()
        if self._finish_timer is not None:
            self._finish_timer.stop()
        self.app.push_screen(self.next_screen)

    def action_skip(self) -> None:
        """Allow user to skip the splash early."""
        self._finish()
