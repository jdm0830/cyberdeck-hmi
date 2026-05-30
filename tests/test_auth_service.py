"""Tests for src/services/auth_service — authentication backends."""

import json
from pathlib import Path

import pytest

from src.services.auth_service import AuthBackend, FileHashBackend


class TestFileHashBackend:
    """Tests for the default password-hash authentication backend."""

    @pytest.fixture
    def tmp_auth_dir(self, tmp_path: Path):
        """Return a temporary auth directory and patch the backend to use it."""
        auth_dir = tmp_path / "cyberdeck"
        auth_dir.mkdir(parents=True)
        return auth_dir

    @pytest.fixture
    def backend(self, tmp_auth_dir: Path):
        """Create a FileHashBackend using a temp directory."""
        return FileHashBackend(
            max_attempts=3,
            lockout_duration_seconds=30,
            data_dir=tmp_auth_dir,
        )

    def test_default_pin_on_first_use(self, backend):
        """A default PIN of '0000' is created on __init__ if no hash file."""
        assert backend._hash_path.exists()
        assert backend.authenticate("0000") is True

    def test_set_pin_and_auth(self, backend):
        backend.set_pin("1234")
        assert backend.authenticate("1234") is True
        assert backend.authenticate("0000") is False

    def test_wrong_pin_triggers_failure(self, backend):
        backend.set_pin("1234")
        assert backend.authenticate("0000") is False
        assert backend._lockout_path.exists()

    def test_lockout_after_max_attempts(self, backend):
        backend.set_pin("1234")
        # 3 failures
        backend.authenticate("0000")
        backend.authenticate("0000")
        backend.authenticate("0000")
        locked, remaining = backend.is_locked_out()
        assert locked is True
        assert remaining > 0
        # Auth should be blocked now
        assert backend.authenticate("1234") is False

    def test_success_resets_attempts(self, backend):
        backend.set_pin("1234")
        backend.authenticate("0000")  # 1 failure
        assert backend.authenticate("1234") is True  # correct
        locked, remaining = backend.is_locked_out()
        assert locked is False

    def test_lockout_expires(self, backend):
        backend.lockout_duration_seconds = 0  # instant expiry
        backend.set_pin("1234")
        for _ in range(3):
            backend.authenticate("0000")
        locked, _ = backend.is_locked_out()
        assert locked is False  # 0-second lockout means immediate expiry

    def test_backend_is_abc_instance(self, backend):
        assert isinstance(backend, AuthBackend)

    def test_hash_file_contents(self, backend):
        backend.set_pin("9999")
        content = backend._hash_path.read_text()
        # Hash starts with either "bcrypt:" or "pbkdf2:"
        assert content.startswith(("bcrypt:", "pbkdf2:"))

    def test_lockout_file_json_format(self, backend):
        backend.set_pin("1234")
        backend.authenticate("wrong")
        data = json.loads(backend._lockout_path.read_text())
        assert "attempts" in data

    def test_no_instant_relock_after_expiry(self, tmp_auth_dir):
        """BUG-07 regression: a single wrong guess after a lockout expires must
        not immediately re-lock (the stale attempt counter must be cleared)."""
        b = FileHashBackend(max_attempts=3, lockout_duration_seconds=0, data_dir=tmp_auth_dir)
        b.set_pin("1234")
        for _ in range(3):
            b.authenticate("0000")  # reach the lockout threshold
        # 0-second duration => already expired; is_locked_out clears the file.
        assert b.is_locked_out()[0] is False
        assert not b._lockout_path.exists()
        # One more wrong guess must NOT instantly re-lock.
        b.authenticate("0000")
        assert b.is_locked_out()[0] is False
        # It still takes a fresh run of max_attempts to lock again.
        b.authenticate("0000")
        b.authenticate("0000")
        # (lockout_duration_seconds is 0, so it expires immediately again)
        assert b.is_locked_out()[0] is False

    def test_partial_failures_below_max_not_locked(self, backend):
        """A timestamp is only written at the threshold; below it, never locked."""
        backend.set_pin("1234")
        backend.authenticate("0000")  # 1 of 3
        assert backend.is_locked_out()[0] is False
        backend.authenticate("0000")  # 2 of 3
        assert backend.is_locked_out()[0] is False

    def test_set_pin_is_atomic_no_temp_left(self, backend):
        """NEW-13: set_pin writes via a temp file then replaces; no .tmp lingers."""
        backend.set_pin("4321")
        assert backend.authenticate("4321") is True
        assert not backend._hash_path.with_suffix(".tmp").exists()
