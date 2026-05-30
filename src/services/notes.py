# CyberDeckOS — Notes Service

"""Read/locate the deck scratchpad notes file (``notes.md``).

A tiny, dependency-free helper so :class:`~src.screens.notes_screen.NotesScreen`
stays trivial and the path/loading logic is unit-testable. Path resolution
follows the same precedence as the prefs store: ``$CYBERDECK_NOTES`` ->
``/etc/cyberdeck/notes.md`` -> ``~/.config/cyberdeck/notes.md``.
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path

PLACEHOLDER = "# Notes\n\nNo notes yet — press Edit to start writing.\n"


def notes_path() -> Path:
    """Return the resolved path to the notes file (not guaranteed to exist)."""
    if env := os.getenv("CYBERDECK_NOTES"):
        return Path(env)
    system_dir = Path("/etc/cyberdeck")
    if system_dir.is_dir():
        return system_dir / "notes.md"
    return Path.home() / ".config" / "cyberdeck" / "notes.md"


def ensure_parent(path: Path | None = None) -> Path:
    """Create the notes file's parent directory if needed; return the path."""
    path = path or notes_path()
    # Best-effort: a read-only location shouldn't crash the screen.
    with contextlib.suppress(OSError):
        path.parent.mkdir(parents=True, exist_ok=True)
    return path


def load_notes(path: Path | None = None) -> str:
    """Return the notes file's contents, or a friendly placeholder.

    Never raises: a missing file or an unreadable path both degrade to the
    placeholder text so the screen can always render something.
    """
    path = path or notes_path()
    try:
        if not path.exists():
            return PLACEHOLDER
        text = path.read_text(encoding="utf-8")
    except OSError:
        return PLACEHOLDER
    return text if text.strip() else PLACEHOLDER
