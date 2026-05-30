"""Tests for src/services/process_runner — async process execution."""

import asyncio
import time

import pytest

from src.services.process_runner import ProcessResult, ProcessRunner


class TestProcessRunner:
    """Smoke tests for ProcessRunner foreground and detached modes."""

    @pytest.fixture
    def runner(self):
        return ProcessRunner()

    @pytest.mark.asyncio
    async def test_run_echo(self, runner):
        result = await runner.run("echo hello")
        assert result.returncode == 0
        assert "hello" in result.stdout
        assert result.stderr == ""
        assert result.command == "echo hello"
        assert result.duration_ms >= 0

    @pytest.mark.asyncio
    async def test_run_nonexistent_command(self, runner):
        with pytest.raises(FileNotFoundError):
            await runner.run("/nonexistent/bin/foo")

    @pytest.mark.asyncio
    async def test_run_with_env(self, runner):
        result = await runner.run('bash -c "echo $MY_VAR"', env={"MY_VAR": "world"})
        assert "world" in result.stdout

    @pytest.mark.asyncio
    async def test_run_without_capture(self, runner):
        result = await runner.run("echo uncaptured", capture_output=False)
        assert result.stdout == ""
        assert result.stderr == ""

    @pytest.mark.asyncio
    async def test_run_detached(self, runner):
        proc = await runner.run_detached("sleep 5")
        assert proc.pid > 0
        assert proc.poll() is None  # still running
        proc.terminate()
        proc.wait(timeout=2)

    @pytest.mark.asyncio
    async def test_terminate(self, runner):
        proc = await runner.run_detached("sleep 30")
        await runner.terminate(proc.pid)
        assert proc.poll() is not None  # terminated

    @pytest.mark.asyncio
    async def test_run_terminal_mode_is_stepping_stone(self, runner):
        """terminal=True currently uses Popen pipes; doesn't crash."""
        result = await runner.run("echo terminal-test", terminal=True)
        assert result.returncode == 0
        assert "terminal-test" in result.stdout


class TestProcessResult:
    def test_dataclass_fields(self):
        r = ProcessResult(
            returncode=0,
            stdout="out",
            stderr="err",
            command="cmd",
            duration_ms=100,
        )
        assert r.returncode == 0
        assert r.duration_ms == 100
