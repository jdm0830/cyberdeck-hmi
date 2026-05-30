# CyberDeckOS — Async Process Runner

"""Execute shell commands asynchronously with optional PTY, capture, and detach."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import shlex
import signal
import subprocess
import time
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class ProcessResult:
    """Outcome of a finished process invocation.

    Attributes:
        returncode: Exit status returned by the process.
        stdout: Captured standard output (decoded as UTF-8).
        stderr: Captured standard error (decoded as UTF-8).
        command: The original command string that was executed.
        duration_ms: Wall-clock execution time in milliseconds.
    """

    returncode: int
    stdout: str
    stderr: str
    command: str
    duration_ms: int
    truncated: bool = False


class ProcessRunner:
    """Async wrapper around subprocess execution.

    Supports foreground runs with stdout/stderr capture, detached launches,
    and a stepping-stone terminal mode (full PTY allocation is TODO).
    """

    def _merge_env(self, env: dict[str, str] | None) -> dict[str, str] | None:
        """Merge user-supplied env overrides into a copy of ``os.environ``."""
        if env is None:
            return None
        merged = os.environ.copy()
        merged.update(env)
        return merged

    # Default cap on captured output (1 MiB). On low-RAM cyberdeck hardware an
    # unbounded command (e.g. ``cat /dev/zero``) would otherwise exhaust memory.
    DEFAULT_MAX_OUTPUT_BYTES = 1024 * 1024

    async def _read_capped(
        self,
        reader: asyncio.StreamReader | None,
        cap: int,
        proc: asyncio.subprocess.Process,
    ) -> tuple[bytes, bool]:
        """Read from *reader* up to *cap* bytes; return (data, truncated).

        On overflow the child process is killed immediately. This is essential:
        if we simply stopped reading one stream while the process kept producing
        output, its pipe buffer would fill, the process would block on write, and
        a concurrent read of the *other* stream would never see EOF — a deadlock.
        Killing closes both pipes so the sibling read can finish.
        """
        if reader is None:
            return b"", False
        chunks: list[bytes] = []
        total = 0
        truncated = False
        while True:
            chunk = await reader.read(65536)
            if not chunk:
                break
            if total + len(chunk) > cap:
                chunks.append(chunk[: cap - total])
                truncated = True
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
                break
            chunks.append(chunk)
            total += len(chunk)
        return b"".join(chunks), truncated

    async def run(
        self,
        command: str,
        *,
        terminal: bool = False,
        working_directory: str | None = None,
        env: dict[str, str] | None = None,
        capture_output: bool = True,
        max_output_bytes: int | None = None,
    ) -> ProcessResult:
        """Execute *command* asynchronously and return its result.

        When ``terminal`` is ``False`` (the default) the command is run via
        :func:`asyncio.create_subprocess_exec` and stdout/stderr are captured.

        When ``terminal`` is ``True`` the command is currently run via
        :class:`subprocess.Popen` in a thread executor with pipes. True PTY
        allocation via :func:`pty.openpty` is planned but not yet implemented.

        Args:
            command: Shell command string (safely parsed with :func:`shlex.split`).
            terminal: Whether to allocate a pseudo-terminal.
            working_directory: Directory to switch to before launching.
            env: Extra environment variables merged into ``os.environ``.
            capture_output: If ``False``, stdout/stderr are not captured and
                the corresponding :attr:`ProcessResult` fields will be empty.

        Returns:
            A :class:`ProcessResult` describing the completed process.
        """
        merged_env = self._merge_env(env)
        args = shlex.split(command)
        if not args:
            raise ValueError("Cannot run an empty command")
        cap = max_output_bytes if max_output_bytes is not None else self.DEFAULT_MAX_OUTPUT_BYTES
        truncated = False
        start = time.monotonic()

        if terminal:
            # TODO(W1-C): Implement true PTY allocation with pty.openpty().
            # For now we use Popen with pipes as a stepping stone.
            loop = asyncio.get_running_loop()
            proc = await loop.run_in_executor(
                None,
                lambda: subprocess.Popen(
                    args,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    cwd=working_directory,
                    env=merged_env,
                ),
            )
            if capture_output:
                stdout_bytes, stderr_bytes = await loop.run_in_executor(None, proc.communicate)
                if len(stdout_bytes) > cap:
                    stdout_bytes = stdout_bytes[:cap]
                    truncated = True
                if len(stderr_bytes) > cap:
                    stderr_bytes = stderr_bytes[:cap]
                    truncated = True
            else:
                await loop.run_in_executor(None, proc.wait)
                stdout_bytes = b""
                stderr_bytes = b""
            returncode = proc.returncode
        else:
            proc = await asyncio.create_subprocess_exec(
                *args,
                stdout=asyncio.subprocess.PIPE if capture_output else None,
                stderr=asyncio.subprocess.PIPE if capture_output else None,
                cwd=working_directory,
                env=merged_env,
            )
            if capture_output:
                # Read both streams concurrently so a full pipe on one never
                # blocks draining the other; _read_capped kills the process on
                # overflow which unblocks the sibling read.
                (stdout_bytes, t_out), (stderr_bytes, t_err) = await asyncio.gather(
                    self._read_capped(proc.stdout, cap, proc),
                    self._read_capped(proc.stderr, cap, proc),
                )
                truncated = t_out or t_err
                await proc.wait()
            else:
                await proc.wait()
                stdout_bytes = b""
                stderr_bytes = b""
            returncode = proc.returncode

        duration_ms = int((time.monotonic() - start) * 1000)
        return ProcessResult(
            returncode=returncode or 0,
            stdout=stdout_bytes.decode("utf-8", errors="replace"),
            stderr=stderr_bytes.decode("utf-8", errors="replace"),
            command=command,
            duration_ms=duration_ms,
            truncated=truncated,
        )

    async def run_detached(
        self,
        command: str,
        *,
        working_directory: str | None = None,
        env: dict[str, str] | None = None,
    ) -> subprocess.Popen:
        """Launch *command* in the background without awaiting completion.

        Standard streams are redirected to :data:`subprocess.DEVNULL` so the
        child process does not block waiting for a reader.

        Args:
            command: Shell command string (safely parsed with :func:`shlex.split`).
            working_directory: Directory to switch to before launching.
            env: Extra environment variables merged into ``os.environ``.

        Returns:
            The :class:`subprocess.Popen` instance so the caller can inspect
            ``pid`` or ``poll()`` as desired.
        """
        merged_env = self._merge_env(env)
        args = shlex.split(command)
        if not args:
            raise ValueError("Cannot run an empty command")
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            lambda: subprocess.Popen(
                args,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                cwd=working_directory,
                env=merged_env,
            ),
        )

    async def terminate(self, pid: int) -> None:
        """Gracefully terminate a process and force-kill if necessary.

        Sends ``SIGTERM``, waits up to two seconds, then sends ``SIGKILL``
        if the process is still alive.

        Args:
            pid: Process ID to terminate.
        """
        logger.debug("Sending SIGTERM to pid %d", pid)
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            logger.debug("Process %d already exited before SIGTERM", pid)
            return

        await asyncio.sleep(2)

        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            logger.debug("Process %d exited after SIGTERM", pid)
            return

        logger.warning("Sending SIGKILL to pid %d", pid)
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            logger.debug("Process %d exited between check and SIGKILL", pid)
