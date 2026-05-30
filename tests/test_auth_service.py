"""Tests for src/services/auth_service — authentication backends."""

import json
import os
import tempfile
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
        b = FileHashBackend(
            max_attempts=3,
            lockout_duration_seconds=30,
        )
        # Monkeypatch the internal paths to our temp dir
        b._hash_file = tmp_auth_dir / "auth.hash"
        b._lockout_file = tmp_auth_dir / "auth.lockout"
        return b

    def test_default_pin_on_first_use(self, backend):
        """A default PIN should be generated if no hash file exists."""
        assert not backend._hash_file.exists()
        # authenticate triggers hash creation with default PIN "0000"
        assert backend.authenticate("0000") is True
        assert backend._hash_file.exists()

    def test_set_pin_and_auth(self, backend):
        backend.set_pin("1234")
        assert backend.authenticate("1234") is True
        assert backend.authenticate("0000") is False

    def test_wrong_pin_triggers_failure(self, backend):
        backend.set_pin("1234")
        assert backend.authenticate("0000") is False
        assert backend._lockout_file.exists()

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
        content = backend._hash_file.read_text()
        # Default bcrypt encoding prefix
        assert content.startswith("2b$")

    def test_lockout_file_json_format(self, backend):
        backend.set_pin("1234")
        backend.authenticate("wrong")
        data = json.loads(backend._lockout_file.read_text())
        assert "attempts" in data
        assert "timestamp" in data
