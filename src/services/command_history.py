# CyberDeckOS — last-used command line per tool

"""Remember what the user actually ran, so a repeat scan is one button press.

The toolkit gives every tool a *default* command; the fb HMI's line editor
(:mod:`src.fb.editline`) lets the user turn that into a real one — a target, an
interface, a port range. Retyping that on an on-screen keyboard for every rerun
would make the editor a tax rather than a feature, so the edited line is kept
here, keyed by ``<category>:<tool>``, and prefills the field next time.

Deliberately *not* part of ``prefs.json``: preferences are settings a user
chooses, while this is a usage trail (it names hosts they scanned). Separate
file, separate lifetime — deleting it loses nothing but convenience.

Same atomic-write and never-raise-on-load discipline as
:class:`~src.services.prefs.PrefsStore`: a corrupt file costs the history, not
the HMI.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# Bounded so a long-lived deck can't grow the file without limit; the oldest
# entries are the ones you are least likely to rerun.
MAX_ENTRIES = 200


class CommandHistory(BaseModel):
    """The last command line run for each ``<category>:<tool>`` key."""

    last: dict[str, str] = Field(default_factory=dict)


def resolve_history_path() -> Path:
    """``$CYBERDECK_CMD_HISTORY`` -> ``/etc/cyberdeck`` -> ``~/.config/cyberdeck``."""
    if env := os.getenv("CYBERDECK_CMD_HISTORY"):
        return Path(env)
    system_dir = Path("/etc/cyberdeck")
    if system_dir.is_dir():
        return system_dir / "command-history.json"
    return Path.home() / ".config" / "cyberdeck" / "command-history.json"


class CommandHistoryStore:
    """Load/save :class:`CommandHistory` as ``command-history.json`` (atomic)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or resolve_history_path()

    def load(self) -> CommandHistory:
        if not self.path.exists():
            return CommandHistory()
        try:
            return CommandHistory.model_validate(json.loads(self.path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError, ValueError) as exc:
            logger.warning("Invalid command history at %s (%s); starting fresh", self.path, exc)
            return CommandHistory()

    def save(self, history: CommandHistory) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(history.model_dump(), indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)

    # --- the two calls the runtime actually makes ---------------------------

    def recall(self, key: str) -> str | None:
        """The last command run for *key*, or None if it has never been run."""
        return self.load().last.get(key)

    def remember(self, key: str, command: str) -> None:
        """Record *command* as the last one run for *key* (best effort).

        Never raises: a read-only or full filesystem must not stop a tool from
        launching. Re-inserting the key moves it to the end, so the eviction
        below drops genuinely stale entries rather than recently-used ones.
        """
        try:
            history = self.load()
            history.last.pop(key, None)
            history.last[key] = command
            while len(history.last) > MAX_ENTRIES:
                del history.last[next(iter(history.last))]
            self.save(history)
        except OSError as exc:
            logger.warning("Could not persist the command for %s (%s)", key, exc)
