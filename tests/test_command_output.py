"""The captured-command screen runs a tool and linkifies its output."""

from __future__ import annotations

import pytest
from textual.app import App
from textual.widgets import Static

from src.screens.command_output import CommandOutputScreen, _tidy, from_item
from src.screens.terminal import TerminalScreen


def test_tidy_strips_trailing_ws_and_collapses_blanks():
    raw = "iface   \n  addr 10.0.0.1   \n\n\n\nend\n"
    assert _tidy(raw) == "iface\n  addr 10.0.0.1\n\nend"


def test_tidy_expands_tabs():
    assert _tidy("a\tb") == "a    b"


class _Mounts(App):
    def __init__(self, screen) -> None:
        self._screen = screen
        super().__init__()

    def on_mount(self) -> None:
        self.push_screen(self._screen)


async def _wait_for(pilot, needle: str, tries: int = 40) -> str:
    for _ in range(tries):
        body = str(pilot.app.screen.query_one("#cmd-body", Static).render())
        if needle in body and "Running" not in body:
            return body
        await pilot.pause(0.05)
    return str(pilot.app.screen.query_one("#cmd-body", Static).render())


@pytest.mark.asyncio
async def test_command_output_renders_values_and_exit_code():
    async with _Mounts(CommandOutputScreen("echo 10.0.0.5 22/tcp")).run_test(
        size=(60, 20)
    ) as pilot:
        body = await _wait_for(pilot, "10.0.0.5")
        assert "10.0.0.5" in body  # value captured + rendered
        assert "22" in body
        assert "exit 0" in body


@pytest.mark.asyncio
async def test_command_output_reports_failure():
    async with _Mounts(CommandOutputScreen("false")).run_test(size=(60, 20)) as pilot:
        body = await _wait_for(pilot, "exit 1")
        assert "exit 1" in body


@pytest.mark.asyncio
async def test_columns_env_is_set_for_width_aware_tools():
    # The panel width is exported as $COLUMNS so tools wrap to the screen, not 80.
    async with _Mounts(CommandOutputScreen('bash -c "echo cols=$COLUMNS"')).run_test(
        size=(53, 20)
    ) as pilot:
        body = await _wait_for(pilot, "cols=")
        assert "cols=50" in body  # 53 - 3


@pytest.mark.asyncio
async def test_bad_markup_falls_back_to_plain_text():
    # A tool runner must never crash on odd output: invalid markup → escaped plain.
    screen = CommandOutputScreen("true")
    async with _Mounts(screen).run_test(size=(53, 20)) as pilot:
        await _wait_for(pilot, "exit 0")
        screen._update("dangling [/] tag", plain_fallback="safe [output]")
        await pilot.pause()
        body = str(screen.query_one("#cmd-body", Static).render())
        assert "safe [output]" in body


@pytest.mark.asyncio
async def test_from_item_builds_screen():
    from src.models import MenuItem

    item = MenuItem(id="scan", label="scan", type="command", exec="echo 10.0.0.9")
    async with _Mounts(from_item(item)).run_test(size=(60, 20)) as pilot:
        body = await _wait_for(pilot, "10.0.0.9")
        assert "10.0.0.9" in body


@pytest.mark.asyncio
async def test_terminal_shows_notice_when_suspend_unsupported():
    # run_test has no controlling tty, so App.suspend raises SuspendNotSupported —
    # the same condition as the browser emulator. An interactive tool must NOT be
    # run headless (it would die/hang); the screen shows a "needs a terminal" notice.
    async with _Mounts(TerminalScreen("htop", label="htop")).run_test(size=(60, 20)) as pilot:
        for _ in range(40):
            if isinstance(pilot.app.screen, CommandOutputScreen):
                break
            await pilot.pause(0.05)
        assert isinstance(pilot.app.screen, CommandOutputScreen)
        await pilot.pause()
        body = str(pilot.app.screen.query_one("#cmd-body", Static).render())
        assert "interactive terminal" in body
        # Re-run is hidden for a notice (nothing to re-run).
        from textual.widgets import Button

        assert not pilot.app.screen.query_one("#btn-rerun", Button).display
