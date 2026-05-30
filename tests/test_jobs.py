"""Tests for the jobs registry service and the Jobs tray screen."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from textual.app import App
from textual.widgets import Button, Static

from src.screens.jobs_screen import JobsScreen
from src.services.jobs import Job, JobRegistry, pid_alive

# --------------------------------------------------------------------------- #
# JobRegistry (pure)
# --------------------------------------------------------------------------- #


def test_register_and_list_with_live_pid():
    reg = JobRegistry()
    job = reg.register("backup", os.getpid())  # our own pid is alive
    assert isinstance(job, Job)
    assert job.name == "backup"
    listed = reg.list()
    assert len(listed) == 1
    assert listed[0].pid == os.getpid()


def test_dead_pid_is_reaped_from_list():
    reg = JobRegistry()
    # PID 1 exists; use an implausibly-high pid that won't be running.
    reg.register("ghost", 2_000_000_000)
    assert reg.list() == []  # pruned because not alive


def test_forget_removes_without_signal():
    reg = JobRegistry()
    reg.register("x", os.getpid())
    reg.forget(os.getpid())
    assert reg.list() == []


def test_register_falls_back_to_pid_name():
    reg = JobRegistry()
    job = reg.register("", 4242)
    assert job.name == "pid 4242"


def test_kill_signals_real_child_and_forgets_it():
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    reg = JobRegistry()
    reg.register("sleeper", proc.pid)
    assert any(j.pid == proc.pid for j in reg.list())

    assert reg.kill(proc.pid) is True
    proc.wait(timeout=5)
    assert reg.list() == []  # forgotten after kill


def test_kill_missing_pid_returns_false_but_forgets():
    reg = JobRegistry()
    reg.register("ghost", 2_000_000_001)
    assert reg.kill(2_000_000_001) is False
    assert reg.list() == []


def test_pid_alive_self_and_dead():
    assert pid_alive(os.getpid()) is True
    assert pid_alive(2_000_000_002) is False
    assert pid_alive(0) is False


def test_clear_empties_registry():
    reg = JobRegistry()
    reg.register("a", os.getpid())
    reg.clear()
    assert reg.list() == []


# --------------------------------------------------------------------------- #
# JobsScreen (mount + interaction)
# --------------------------------------------------------------------------- #


class _Mounts(App):
    def __init__(self, screen) -> None:
        self._screen = screen
        super().__init__()

    def on_mount(self) -> None:
        self.push_screen(self._screen)


@pytest.mark.asyncio
async def test_jobs_screen_mounts_empty():
    reg = JobRegistry()
    screen = JobsScreen(registry=reg)
    async with _Mounts(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        await pilot.pause()
        empty = screen.query_one("#jobs-empty", Static)
        assert "No background jobs" in str(empty.render())


@pytest.mark.asyncio
async def test_jobs_screen_lists_and_kills_a_job():
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    reg = JobRegistry()
    reg.register("sleeper", proc.pid)

    screen = JobsScreen(registry=reg)
    async with _Mounts(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        await pilot.pause()  # let the refresh worker populate rows
        kill_btn = screen.query_one(f"#kill-job--{proc.pid}", Button)
        kill_btn.press()
        await pilot.pause()
        await pilot.pause()

    proc.wait(timeout=5)
    assert reg.list() == []
