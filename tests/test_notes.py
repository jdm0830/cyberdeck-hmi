"""Tests for the notes service + NotesScreen."""

from __future__ import annotations

import pytest
from textual.app import App
from textual.widgets import Static

from src.services import notes as notes_svc

# --------------------------------------------------------------------------- #
# notes service
# --------------------------------------------------------------------------- #


def test_notes_path_honors_env(tmp_path, monkeypatch):
    target = tmp_path / "custom.md"
    monkeypatch.setenv("CYBERDECK_NOTES", str(target))
    assert notes_svc.notes_path() == target


def test_load_notes_missing_returns_placeholder(tmp_path, monkeypatch):
    monkeypatch.delenv("CYBERDECK_NOTES", raising=False)
    missing = tmp_path / "nope.md"
    assert notes_svc.load_notes(missing) == notes_svc.PLACEHOLDER


def test_load_notes_reads_content(tmp_path):
    f = tmp_path / "notes.md"
    f.write_text("# Heist plan\n- step 1\n", encoding="utf-8")
    assert "Heist plan" in notes_svc.load_notes(f)


def test_load_notes_blank_file_is_placeholder(tmp_path):
    f = tmp_path / "notes.md"
    f.write_text("   \n\n", encoding="utf-8")
    assert notes_svc.load_notes(f) == notes_svc.PLACEHOLDER


def test_ensure_parent_creates_dir(tmp_path):
    target = tmp_path / "deep" / "notes.md"
    notes_svc.ensure_parent(target)
    assert target.parent.is_dir()


# --------------------------------------------------------------------------- #
# NotesScreen mount + interaction
# --------------------------------------------------------------------------- #


class _Mounts(App):
    def __init__(self, screen) -> None:
        self._screen = screen
        super().__init__()

    def on_mount(self) -> None:
        self.push_screen(self._screen)


@pytest.mark.asyncio
async def test_notes_screen_mounts_and_refresh(tmp_path, monkeypatch):
    f = tmp_path / "notes.md"
    f.write_text("# Initial\n", encoding="utf-8")
    monkeypatch.setenv("CYBERDECK_NOTES", str(f))

    from src.screens.notes_screen import NotesScreen

    screen = NotesScreen()
    async with _Mounts(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        body = screen.query_one("#notes-body", Static)
        assert "Initial" in str(body.render())

        # Change the file on disk, then press Refresh to pick it up.
        f.write_text("# Updated notes\n", encoding="utf-8")
        screen.query_one("#btn-refresh").press()
        await pilot.pause()
        assert "Updated notes" in str(body.render())
