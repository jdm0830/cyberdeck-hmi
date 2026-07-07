# CyberDeckOS — Terminal Screen

"""Run an external command fullscreen, then return to the menu on exit."""

from __future__ import annotations

import os
import shlex
import subprocess

from rich.markup import escape
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Static


class TerminalScreen(Screen):
    """Execute a command and wait for it to finish.

    For a foreground command the TUI is *suspended* (the terminal is handed to
    the child process via :meth:`App.suspend`) and resumes when the child exits,
    showing a toast with the exit code. Detached commands are launched in their
    own session so ``init`` reaps them, then control returns immediately.

    Commands are tokenised with :func:`shlex.split` and run with ``shell=False``
    to avoid shell-injection from YAML-supplied command strings.
    """

    DEFAULT_CSS = """
    TerminalScreen {
        align: center middle;
    }
    TerminalScreen #terminal-status {
        content-align: center middle;
        color: $text-muted;
        height: auto;
    }
    TerminalScreen #terminal-hint {
        content-align: center middle;
        color: $text-muted;
        height: auto;
        margin-top: 1;
    }
    """

    def __init__(
        self,
        command: str,
        working_directory: str | None = None,
        env: dict[str, str] | None = None,
        detach: bool = False,
        label: str | None = None,
        **kwargs,
    ) -> None:
        self.command = command
        self.working_directory = working_directory
        self.env = env
        self.detach = detach
        self.label = label
        self._proc: subprocess.Popen | None = None
        super().__init__(**kwargs)

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(f"Running: {self.command}", id="terminal-status")
            yield Static("Press Esc or wait for process exit to return", id="terminal-hint")

    def on_mount(self) -> None:
        """Launch the process once the screen has painted."""
        # Defer so the screen is fully composed before we suspend/handoff.
        self.call_after_refresh(self._launch)

    def _build_env(self) -> dict[str, str]:
        env = os.environ.copy()
        if self.env:
            env.update(self.env)
        return env

    def _launch(self) -> None:
        if self.detach:
            self._launch_detached()
        else:
            self._launch_foreground()

    def _launch_foreground(self) -> None:
        """Suspend the TUI, hand the terminal to the child, then resume.

        Handing off needs a real controlling terminal (fbterm on the deck). In
        the browser emulator / headless (textual-serve) there is none, so
        ``App.suspend`` raises :class:`SuspendNotSupported`; there we show a
        "needs a terminal" notice rather than run an interactive tool headless.
        """
        from textual.app import SuspendNotSupported

        try:
            args = shlex.split(self.command)
        except ValueError as exc:
            self.app.notify(f"Invalid command: {exc}", severity="error")
            self.app.pop_screen()
            return

        returncode = 0
        # App.suspend() restores the terminal so the child (htop, vim, …) owns it.
        try:
            with self.app.suspend():
                try:
                    returncode = subprocess.call(
                        args,
                        cwd=self.working_directory,
                        env=self._build_env(),
                    )
                except (FileNotFoundError, OSError) as exc:
                    returncode = 127
                    print(f"cyberdeck: failed to launch {self.command!r}: {exc}")
        except SuspendNotSupported:
            self._show_no_tty_notice()
            return

        self._return_to_menu(returncode)

    def _show_no_tty_notice(self) -> None:
        """No tty for the handoff (browser emulator): explain instead of hanging.

        Interactive tools (htop, msfconsole, editors, live monitors) need a real
        terminal, which only exists on the deck (fbterm). Rather than run them
        headless — where they die on EOF or hang forever — show a clear notice.
        Info tools don't reach here: they run in capture mode (see the toolkit).
        """
        from .command_output import CommandOutputScreen

        name = self.label or self.command
        notice = (
            f"[b]{escape(name)}[/b] needs an interactive terminal.\n\n"
            "[$text-muted]It runs on the deck (fbterm), which hands the real "
            "terminal to the tool. There's no terminal to hand off here in the "
            "browser emulator.[/]"
        )
        self.app.switch_screen(CommandOutputScreen(self.command, label=self.label, notice=notice))

    def _launch_detached(self) -> None:
        """Launch in the background (reparented to init) and pop back to menu."""
        try:
            args = shlex.split(self.command)
        except ValueError as exc:
            self.app.notify(f"Invalid command: {exc}", severity="error")
            self.app.pop_screen()
            return

        try:
            # start_new_session detaches the child into its own session so it is
            # reparented to init and reaped there — no zombie accumulation.
            self._proc = subprocess.Popen(
                args,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                cwd=self.working_directory,
                env=self._build_env(),
                start_new_session=True,
            )
        except (FileNotFoundError, OSError) as exc:
            self.app.notify(f"Failed to launch: {exc}", severity="error")
        self.app.pop_screen()

    def _return_to_menu(self, returncode: int = 0) -> None:
        """Pop back to the menu and show a toast with the exit code."""
        if returncode == 0:
            self.app.notify("Process exited successfully")
        else:
            self.app.notify(f"Process exited with code {returncode}", severity="error")
        self.app.pop_screen()
