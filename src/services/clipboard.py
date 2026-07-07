# CyberDeckOS — Clipboard + History

"""In-app clipboard with a persistent history.

The deck runs under ``fbterm`` with no OS clipboard, so copy/paste is entirely
in-app: tapping a value calls ``app.action_copy`` which lands here. Entries are
kept most-recent-first, de-duplicated (re-copying a value moves it to the top),
capped at :data:`MAX_ENTRIES`, and persisted atomically as JSON so history
survives a reload or a fresh session — same pattern as
:class:`src.services.prefs.PrefsStore`.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from pydantic import BaseModel, Field

from ..copyable import classify

logger = logging.getLogger(__name__)

MAX_ENTRIES = 50  # how many copied values we retain on disk
RECENT_DEFAULT = 5  # how many the long-press popup shows


class ClipEntry(BaseModel):
    """One copied value plus its detected kind (mac/ipv4/port/…)."""

    value: str
    kind: str = "text"


class ClipboardState(BaseModel):
    """Serialisable clipboard: newest entry first."""

    entries: list[ClipEntry] = Field(default_factory=list)


class Clipboard:
    """In-memory clipboard backed by a :class:`ClipboardStore`.

    Not thread-safe; driven from the Textual event loop only.
    """

    def __init__(self, store: ClipboardStore | None = None) -> None:
        self._store = store or ClipboardStore()
        self._state = self._store.load()

    @property
    def entries(self) -> list[ClipEntry]:
        return self._state.entries

    @property
    def current(self) -> ClipEntry | None:
        """The most-recently-copied entry (what a plain Paste inserts)."""
        return self._state.entries[0] if self._state.entries else None

    def recent(self, n: int = RECENT_DEFAULT) -> list[ClipEntry]:
        return self._state.entries[:n]

    def add(self, value: str, kind: str | None = None) -> ClipEntry:
        """Copy *value* to the top, collapsing any existing duplicate.

        *kind* is auto-detected when omitted. Blank values are ignored.
        """
        value = value.strip()
        entry = ClipEntry(value=value, kind=kind or classify(value) or "text")
        if not value:
            return entry
        # Dedup by exact value: drop any prior copy, then prepend.
        self._state.entries = [e for e in self._state.entries if e.value != value]
        self._state.entries.insert(0, entry)
        del self._state.entries[MAX_ENTRIES:]
        self._persist()
        return entry

    def clear(self) -> None:
        self._state.entries = []
        self._persist()

    def _persist(self) -> None:
        try:
            self._store.save(self._state)
        except OSError:
            logger.warning("Failed to persist clipboard", exc_info=True)


def resolve_clipboard_path() -> Path:
    """Where the clipboard JSON lives (env override → system → user config)."""
    if env := os.getenv("CYBERDECK_CLIPBOARD"):
        return Path(env)
    system_dir = Path("/etc/cyberdeck")
    if system_dir.is_dir():
        return system_dir / "clipboard.json"
    return Path.home() / ".config" / "cyberdeck" / "clipboard.json"


class ClipboardStore:
    """Load/save :class:`ClipboardState` as ``clipboard.json`` (atomic)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or resolve_clipboard_path()

    def load(self) -> ClipboardState:
        if not self.path.exists():
            return ClipboardState()
        try:
            return ClipboardState.model_validate(json.loads(self.path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError, ValueError) as exc:
            logger.warning("Invalid clipboard at %s (%s); starting empty", self.path, exc)
            return ClipboardState()

    def save(self, state: ClipboardState) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state.model_dump(), indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)
