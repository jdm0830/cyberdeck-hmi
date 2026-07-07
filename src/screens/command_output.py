# CyberDeckOS — Captured Command Output

"""Run a CLI tool and show its output with every value tap-to-copy.

This is where copy/paste earns its keep: run ``nmap`` (or any scanner/utility)
in capture mode and its stdout is rendered through :func:`src.copyable.linkify`,
so every IP, MAC, hostname, port and range it prints becomes a single-tap copy
target. Reached from :meth:`MenuScreen._do_launch` for command items that are
neither ``terminal`` (interactive handoff) nor ``background`` (detached job).
"""

from __future__ import annotations

import contextlib
import re

from rich.errors import MarkupError as RichMarkupError
from rich.markup import escape
from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.css.query import NoMatches
from textual.markup import MarkupError as TextualMarkupError
from textual.widgets import Button, Static

from ..copyable import linkify
from ..models import MenuItem
from ..services.process_runner import ProcessRunner
from ._base import DeckScreen


def _tidy(text: str) -> str:
    """Make captured output read well on a narrow panel.

    Strips per-line trailing whitespace (fixed-width tools like ``ss`` pad columns
    with spaces, which otherwise soft-wrap into blank lines) and collapses runs of
    3+ blank lines down to one. Content is untouched, so linkify still works.
    """
    lines = [ln.rstrip() for ln in text.replace("\t", "    ").splitlines()]
    out: list[str] = []
    blanks = 0
    for ln in lines:
        if ln:
            blanks = 0
            out.append(ln)
        else:
            blanks += 1
            if blanks <= 1:
                out.append(ln)
    return "\n".join(out).strip("\n")


def from_item(item: MenuItem) -> CommandOutputScreen:
    """Build a capture screen for a menu command item."""
    return CommandOutputScreen(
        item.exec or "",
        working_directory=item.working_directory,
        env=item.env,
        label=item.label,
    )


class CommandOutputScreen(DeckScreen):
    """Capture a command's output and render it as copyable text."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    CommandOutputScreen { layout: vertical; }
    CommandOutputScreen #cmd-header {
        height: auto;
        content-align: left middle;
        color: $text;
        background: $surface;
        padding: $deck-pad-x;
        border-bottom: solid $border;
    }
    CommandOutputScreen #cmd-scroll { width: 100%; height: 1fr; padding: $deck-pad-x; }
    CommandOutputScreen #cmd-body { height: auto; }
    /* Copyable values read as normal text, highlighting only under the pointer. */
    CommandOutputScreen #cmd-body {
        link-color: $text;
        link-style: none;
        link-color-hover: $accent;
        link-background-hover: $surface;
    }
    CommandOutputScreen #cmd-footer { height: auto; border-top: solid $border; }
    """

    def __init__(
        self,
        command: str,
        working_directory: str | None = None,
        env: dict[str, str] | None = None,
        label: str | None = None,
        notice: str | None = None,
        **kwargs,
    ) -> None:
        self._command = command
        self._working_directory = working_directory
        self._env = env
        self._label = label or command
        # When set, the command is NOT run — the notice is shown instead. Used by
        # TerminalScreen when there's no tty to hand an interactive tool.
        self._notice = notice
        self._runner = ProcessRunner()
        super().__init__(**kwargs)

    def _display_command(self) -> str:
        """The command as the user typed it — unwrap the ``bash -c "…"`` shell."""
        m = re.fullmatch(r'bash -c "(.*)"', self._command)
        return m.group(1) if m else (self._command or self._label)

    def compose_content(self) -> ComposeResult:
        yield Static(f"$ {escape(self._display_command())}", id="cmd-header")
        with VerticalScroll(id="cmd-scroll"):
            yield Static("[$text-muted]Running…[/]", id="cmd-body", markup=True)
        with Horizontal(id="cmd-footer", classes="deck-footer"):
            yield Button("Re-run", id="btn-rerun")
            yield Button("Back", id="btn-back")

    def on_mount(self) -> None:
        if self._notice is not None:
            self._update(self._notice)
            with contextlib.suppress(NoMatches):
                self.query_one("#btn-rerun", Button).display = False
            return
        self._run()

    def _run(self) -> None:
        with contextlib.suppress(NoMatches):
            self.query_one("#cmd-body", Static).update("[$text-muted]Running…[/]")
        self.run_worker(self._run_async(), exclusive=True)

    def _run_env(self) -> dict[str, str]:
        """Env for the run: tell width-aware tools the real panel width.

        Many CLI tools query ``$COLUMNS`` when stdout isn't a tty; setting it to
        the panel's content width makes them wrap to the screen instead of 80.
        """
        env = dict(self._env or {})
        try:
            width = max(40, self.app.size.width - 3)
        except Exception:  # noqa: BLE001 - size may be unavailable very early
            width = 50
        env.setdefault("COLUMNS", str(width))
        return env

    async def _run_async(self) -> None:
        if not self._command:
            self._update("[$error]No command configured.[/]")
            return
        try:
            result = await self._runner.run(
                self._command,
                working_directory=self._working_directory,
                env=self._run_env(),
            )
        except (ValueError, FileNotFoundError, OSError) as exc:
            self._update(f"[$error]Error: {escape(str(exc))}[/]")
            return

        body = result.stdout
        if result.stderr:
            body = f"{body}\n{result.stderr}" if body else result.stderr
        body = _tidy(body)
        if not body:
            body = "(no output)"

        color = "$success" if result.returncode == 0 else "$error"
        meta = (
            f"\n\n[{color}]exit {result.returncode}[/]"
            f"  [$text-muted]· {result.duration_ms} ms"
            f"{' · truncated' if result.truncated else ''}[/]"
        )
        self._update(linkify(body) + meta, plain_fallback=body + meta)

    def _update(self, markup: str, plain_fallback: str | None = None) -> None:
        """Update the body. Never let odd tool output crash the screen: if the
        linkified markup won't parse, fall back to fully-escaped plain text."""
        try:
            body = self.query_one("#cmd-body", Static)
        except NoMatches:
            return
        try:
            body.update(markup)
        except (TextualMarkupError, RichMarkupError):
            body.update(escape(plain_fallback if plain_fallback is not None else markup))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-back":
            self.action_back()
        elif bid == "btn-rerun":
            self._run()

    def action_back(self) -> None:
        self.app.pop_screen()
