"""Tests for the authentication service."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from src.services.auth_service import AuthBackend, FileHashBackend


class TestFileHashBackend:
    """Cover FileHashBackend behaviour."""

    def test_default_pin_created(self, tmp_path: Path) -> None:
        backend = FileHashBackend(data_dir=tmp_path)
        assert backend.authenticate("0000") is True

    def test_wrong_pin_fails(self, tmp_path: Path) -> None:
        backend = FileHashBackend(data_dir=tmp_path)
        assert backend.authenticate("9999") is False

    def test_set_pin(self, tmp_path: Path) -> None:
        backend = FileHashBackend(data_dir=tmp_path)
        backend.set_pin("1234")
        assert backend.authenticate("0000") is False
        assert backend.authenticate("1234") is True

    def test_lockout_after_max_attempts(self, tmp_path: Path) -> None:
        backend = FileHashBackend(
            max_attempts=3, lockout_duration_seconds=60, data_dir=tmp_path
        )
        assert backend.authenticate("9999") is False
        assert backend.authenticate("9999") is False
        assert backend.authenticate("9999") is False
        locked, remaining = backend.is_locked_out()
        assert locked is True
        assert remaining > 0

    def test_success_resets_lockout(self, tmp_path: Path) -> None:
        backend = FileHashBackend(max_attempts=3, data_dir=tmp_path)
        backend.authenticate("9999")  # 1 failure
        backend.authenticate("0000")  # success
        locked, _ = backend.is_locked_out()
        assert locked is False

    def test_lockout_expires(self, tmp_path: Path) -> None:
        backend = FileHashBackend(
            max_attempts=1,
            lockout_duration_seconds=1,
            data_dir=tmp_path,
        )
        backend.authenticate("9999")  # triggers lockout
        assert backend.is_locked_out()[0] is True
        time.sleep(1.1)
        assert backend.is_locked_out()[0] is False
        assert backend.authenticate("0000") is True

    def test_locked_out_blocks_authenticate(self, tmp_path: Path) -> None:
        backend = FileHashBackend(
            max_attempts=2,
            lockout_duration_seconds=60,
            data_dir=tmp_path,
        )
        backend.authenticate("bad")
        backend.authenticate("bad")
        assert backend.is_locked_out()[0] is True
        # Even correct PIN is blocked while locked out
        assert backend.authenticate("0000") is False
