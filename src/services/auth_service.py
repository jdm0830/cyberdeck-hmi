"""Authentication backend services for CyberDeckOS."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import time
from abc import ABC, abstractmethod
from pathlib import Path

logger = logging.getLogger(__name__)


class AuthBackend(ABC):
    """Abstract base class for authentication backends."""

    @abstractmethod
    def authenticate(self, credential: str) -> bool:
        """Validate a credential against the stored secret.

        Args:
            credential: The PIN or password to verify.

        Returns:
            True if the credential is valid, False otherwise.
        """

    @abstractmethod
    def is_locked_out(self) -> tuple[bool, int]:
        """Check whether the account is currently locked out.

        Returns:
            A tuple of (is_locked, seconds_remaining).
        """

    @abstractmethod
    def record_failure(self) -> None:
        """Record a failed authentication attempt."""

    @abstractmethod
    def record_success(self) -> None:
        """Record a successful authentication attempt."""


class FileHashBackend(AuthBackend):
    """File-based hash backend with bcrypt or PBKDF2 fallback.

    Stores a hashed PIN in ``~/.config/cyberdeck/auth.hash``. Supports
    automatic lockout after a configurable number of failed attempts.
    """

    _hash_file_name: str = "auth.hash"
    _lockout_file_name: str = "auth.lockout"

    def __init__(
        self,
        max_attempts: int = 3,
        lockout_duration_seconds: int = 30,
        data_dir: Path | None = None,
    ) -> None:
        """Initialise the backend.

        If no hash file exists, a default PIN of ``"0000"`` is created.
        """
        self.max_attempts = max_attempts
        self.lockout_duration_seconds = lockout_duration_seconds

        if data_dir is None:
            data_dir = Path.home() / ".config" / "cyberdeck"
        self._data_dir = data_dir
        self._data_dir.mkdir(parents=True, exist_ok=True)

        self._hash_path = self._data_dir / self._hash_file_name
        self._lockout_path = self._data_dir / self._lockout_file_name

        if not self._hash_path.exists():
            self.set_pin("0000")
            logger.info("Created default PIN hash at %s", self._hash_path)

    # ------------------------------------------------------------------ #
    # Hash helpers
    # ------------------------------------------------------------------ #

    @staticmethod
    def _has_bcrypt() -> bool:
        """Return True if the ``bcrypt`` package is available."""
        try:
            import bcrypt  # noqa: F401
        except ImportError:
            return False
        return True

    def _hash_pin(self, pin: str) -> str:
        """Hash *pin* and return a serialisable string."""
        if self._has_bcrypt():
            import bcrypt

            encoded = pin.encode("utf-8")
            digest = bcrypt.hashpw(encoded, bcrypt.gensalt())
            return f"bcrypt:{digest.decode('ascii')}"
        else:
            # PBKDF2 fallback – store as base64(salt+hash)
            salt = os.urandom(16)
            digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, 100_000)
            payload = base64.b64encode(salt + digest).decode("ascii")
            return f"pbkdf2:{payload}"

    def _verify_pin(self, pin: str, stored: str) -> bool:
        """Check *pin* against *stored*."""
        if stored.startswith("bcrypt:"):
            import bcrypt

            digest = stored[len("bcrypt:") :].encode("ascii")
            return bcrypt.checkpw(pin.encode("utf-8"), digest)
        elif stored.startswith("pbkdf2:"):
            payload = base64.b64decode(stored[len("pbkdf2:") :].encode("ascii"))
            salt, digest = payload[:16], payload[16:]
            check = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, 100_000)
            return hmac.compare_digest(digest, check)
        return False

    # ------------------------------------------------------------------ #
    # Lockout helpers
    # ------------------------------------------------------------------ #

    def _read_lockout(self) -> dict:
        """Read the lockout JSON file or return an empty dict."""
        if not self._lockout_path.exists():
            return {}
        try:
            with open(self._lockout_path, encoding="utf-8") as fh:
                return json.load(fh)
        except (json.JSONDecodeError, OSError):
            return {}

    def _write_lockout(self, data: dict) -> None:
        """Write *data* to the lockout JSON file atomically."""
        tmp = self._lockout_path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(tmp, self._lockout_path)

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #

    def set_pin(self, pin: str) -> None:
        """Overwrite the stored hash with a new PIN, atomically.

        The hash file is the sole credential store; a non-atomic write that is
        interrupted (e.g. power loss on the cyberdeck) would corrupt it and lock
        the user out permanently. Write to a temp file then ``os.replace`` so the
        on-disk hash is always either the old or the new value, never partial.
        """
        tmp = self._hash_path.with_suffix(".tmp")
        tmp.write_text(self._hash_pin(pin), encoding="utf-8")
        os.replace(tmp, self._hash_path)

    def authenticate(self, credential: str) -> bool:
        """Validate the supplied credential."""
        locked, _ = self.is_locked_out()
        if locked:
            return False

        if not self._hash_path.exists():
            return False

        stored = self._hash_path.read_text(encoding="utf-8").strip()
        if self._verify_pin(credential, stored):
            self.record_success()
            return True

        self.record_failure()
        return False

    def is_locked_out(self) -> tuple[bool, int]:
        """Return (locked, seconds_remaining)."""
        data = self._read_lockout()
        if not data:
            return False, 0

        ts = data.get("timestamp")
        if ts is None:
            # Failures recorded but lockout not yet reached: not locked, and the
            # counter must be preserved so it can still accumulate to the max.
            return False, 0

        elapsed = int(time.time() - ts)
        remaining = self.lockout_duration_seconds - elapsed
        if remaining > 0:
            return True, remaining

        # An actual lockout has expired. Clear the stale counter so the next
        # failed attempt starts a fresh count; otherwise the persisted
        # ``attempts`` (already >= max_attempts) would re-trigger lockout on a
        # single guess.
        self._lockout_path.unlink(missing_ok=True)
        return False, 0

    def record_failure(self) -> None:
        """Increment failure count and trigger lockout if necessary."""
        data = self._read_lockout()
        data["attempts"] = data.get("attempts", 0) + 1

        if data["attempts"] >= self.max_attempts:
            data["timestamp"] = time.time()
            logger.warning(
                "Locked out after %d attempts (duration=%ds)",
                self.max_attempts,
                self.lockout_duration_seconds,
            )

        self._write_lockout(data)

    def record_success(self) -> None:
        """Clear any existing failure / lockout state."""
        # ``missing_ok=True`` avoids a TOCTOU race where the file disappears
        # between an exists() check and unlink() (e.g. concurrent success).
        self._lockout_path.unlink(missing_ok=True)
