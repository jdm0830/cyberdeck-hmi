# CyberDeckOS — Running Jobs Tray

"""List active background work and let the user kill it.

Two sources are merged into one tray:

* **Textual workers** — async tasks running inside the app (``self.app.workers``
  in :class:`WorkerState.RUNNING`). Cancelled with ``worker.cancel()``.
* **Detached jobs** — external processes launched with ``run_detached`` and
  recorded in :data:`src.services.jobs.registry`. Signalled with ``os.kill``.

The list is built on open and rebuilt after a kill or the Refresh button (no
polling timer — rebuilding the tree each tick is too costly on the SPI panel).
"""

from __future__ import annotations

import contextlib
import time

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.css.query import NoMatches
from textual.widgets import Button, Static
from textual.worker import Worker, WorkerState

from ..services.jobs import JobRegistry
from ..services.jobs import registry as default_registry
from ._base import DeckScreen


def _ago(started_at: float) -> str:
    secs = max(0, int(time.time() - started_at))
    if secs < 60:
        return f"{secs}s"
    if secs < 3600:
        return f"{secs // 60}m"
    return f"{secs // 3600}h"


class JobsScreen(DeckScreen):
    """Tray of running workers + detached jobs, each with a Kill button."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    JobsScreen { layout: vertical; }
    JobsScreen #jobs-header {
        height: auto;
        content-align: left middle;
        color: $text;
        background: $surface;
        padding: $deck-pad-x;
        border-bottom: solid $border;
    }
    JobsScreen #jobs-scroll { width: 100%; height: 1fr; padding: $deck-pad-x; }
    JobsScreen #jobs-empty { height: auto; color: $text-muted; padding: 1 0; }
    JobsScreen .job-row { height: auto; width: 100%; }
    JobsScreen .job-label {
        width: 1fr;
        height: $deck-touch;
        content-align: left middle;
        color: $text;
        padding: $deck-pad-x;
    }
    JobsScreen .job-row Button { min-width: $deck-btn-min; min-height: $deck-touch; margin: 0 $deck-gap; }
    JobsScreen #jobs-footer {
        height: auto;
        align: center middle;
        border-top: solid $border;
    }
    JobsScreen #jobs-footer Button { min-height: $deck-touch; margin: 0 $deck-gap; }
    """

    def __init__(self, registry: JobRegistry | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        self._registry = registry if registry is not None else default_registry
        self._worker_index: dict[int, Worker] = {}

    def compose_content(self) -> ComposeResult:
        yield Static("🛠  Running Jobs", id="jobs-header")
        yield VerticalScroll(id="jobs-scroll")
        with Horizontal(id="jobs-footer", classes="deck-footer"):
            yield Button("Refresh", id="btn-refresh", variant="primary")
            yield Button("Back", id="btn-back")

    def on_mount(self) -> None:
        # On-demand only: build the list on open and after a kill/Refresh. No 2s
        # timer — rebuilding the widget tree every tick is the single most
        # expensive recurring repaint on the SPI panel.
        self._schedule_refresh()

    def _schedule_refresh(self) -> None:
        self.run_worker(self._refresh(), name="_jobs_refresh", exclusive=True)

    async def _refresh(self) -> None:
        try:
            scroll = self.query_one("#jobs-scroll", VerticalScroll)
        except NoMatches:
            return
        await scroll.remove_children()

        rows = self._build_rows()
        if not rows:
            await scroll.mount(Static("No background jobs running.", id="jobs-empty"))
            return
        for label, btn_id in rows:
            row = Horizontal(
                Static(label, classes="job-label"),
                Button("Kill", id=btn_id, variant="error"),
                classes="job-row",
            )
            await scroll.mount(row)

    def _build_rows(self) -> list[tuple[str, str]]:
        rows: list[tuple[str, str]] = []

        for worker in self._running_workers():
            label = worker.name or worker.description or "worker"
            rows.append((f"⚙ {label}", f"kill-worker--{id(worker)}"))

        for job in self._registry.list():
            label = f"⬡ {job.name}  (pid {job.pid}, {_ago(job.started_at)})"
            rows.append((label, f"kill-job--{job.pid}"))

        return rows

    def _running_workers(self) -> list[Worker]:
        try:
            workers = list(self.app.workers)
        except Exception:
            return []
        out: list[Worker] = []
        for w in workers:
            if w.state != WorkerState.RUNNING:
                continue
            # Don't list this screen's own refresh worker.
            if w.node is self and w.name == "_jobs_refresh":
                continue
            out.append(w)
        self._worker_index = {id(w): w for w in out}
        return out

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id or ""
        if bid == "btn-back":
            self.action_back()
        elif bid == "btn-refresh":
            self._schedule_refresh()
        elif bid.startswith("kill-job--"):
            self._kill_job(bid.removeprefix("kill-job--"))
        elif bid.startswith("kill-worker--"):
            self._kill_worker(bid.removeprefix("kill-worker--"))

    def _kill_job(self, pid_str: str) -> None:
        pid = _safe_int(pid_str)
        if pid < 0:
            return
        ok = self._registry.kill(pid)
        self.app.notify(
            f"Killed pid {pid}" if ok else f"Couldn't kill pid {pid}",
            severity="information" if ok else "warning",
        )
        self._schedule_refresh()

    def _kill_worker(self, key: str) -> None:
        worker = self._worker_index.get(_safe_int(key))
        if worker is None:
            return
        with contextlib.suppress(Exception):
            worker.cancel()
        self.app.notify(f"Cancelled {worker.name or 'worker'}")
        self._schedule_refresh()

    def action_back(self) -> None:
        self.app.pop_screen()


def _safe_int(value: str) -> int:
    try:
        return int(value)
    except ValueError:
        return -1
