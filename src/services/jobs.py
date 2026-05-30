# CyberDeckOS — Background Jobs Registry

"""Track detached background jobs launched from the deck.

When the menu launches something with ``run_detached`` the child outlives the
TUI frame, so Textual's worker manager never sees it. This module keeps a tiny
in-process registry of those PIDs so the Jobs tray (and status bar) can list,
reap and kill them.

Liveness is probed with ``os.kill(pid, 0)`` (signal 0 = existence check). Dead
children are reaped opportunistically with a non-blocking ``os.waitpid`` so we
don't leave zombies, but the registry tolerates PIDs it never spawned (e.g. when
a job survives a TUI restart) — those simply can't be ``waitpid``-ed.
"""

from __future__ import annotations

import contextlib
import errno
import os
import signal
import time
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Job:
    """A registered detached background job."""

    name: str
    pid: int
    started_at: float = field(default_factory=time.time)


def pid_alive(pid: int) -> bool:
    """True if *pid* refers to a live process we can signal."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError as exc:
        # ESRCH → no such process. EPERM → exists but not ours (still "alive").
        return exc.errno == errno.EPERM
    return True


class JobRegistry:
    """In-memory table of detached jobs keyed by PID.

    Not thread-safe by design — all access happens on Textual's event loop.
    """

    def __init__(self) -> None:
        self._jobs: dict[int, Job] = {}

    def register(self, name: str, pid: int) -> Job:
        """Record a detached job. Returns the stored :class:`Job`."""
        job = Job(name=name or f"pid {pid}", pid=pid)
        self._jobs[pid] = job
        return job

    def forget(self, pid: int) -> None:
        """Drop *pid* from the registry without signalling it."""
        self._jobs.pop(pid, None)

    def _reap(self, pid: int) -> None:
        """Best-effort non-blocking reap so finished children aren't zombies."""
        try:
            reaped, _ = os.waitpid(pid, os.WNOHANG)
            # reaped == 0 → still running; reaped == pid → it exited.
            if reaped == pid:
                self._jobs.pop(pid, None)
        except ChildProcessError:
            # Not our child (e.g. survived a restart) — fall through to kill(0).
            pass
        except OSError:
            pass

    def list(self) -> list[Job]:
        """Return live jobs, reaping any that have exited."""
        for pid in list(self._jobs):
            self._reap(pid)
            if pid in self._jobs and not pid_alive(pid):
                self._jobs.pop(pid, None)
        return sorted(self._jobs.values(), key=lambda j: j.started_at)

    def kill(self, pid: int, sig: int = signal.SIGTERM) -> bool:
        """Signal *pid* and forget it. Returns True if the signal was sent."""
        sent = False
        try:
            os.kill(pid, sig)
            sent = True
        except OSError:
            sent = False
        # Reap if it was our child so we don't leak a zombie.
        with contextlib.suppress(OSError):
            os.waitpid(pid, os.WNOHANG)
        self._jobs.pop(pid, None)
        return sent

    def clear(self) -> None:
        """Forget every job (does not signal them)."""
        self._jobs.clear()


# Module-level singleton shared by the menu launcher and the Jobs tray.
registry = JobRegistry()
