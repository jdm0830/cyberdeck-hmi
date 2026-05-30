# cyberdeck_input — persistence

"""Atomic load/save of ``input-map.json`` as an :class:`InputDeviceConfig`."""

from __future__ import annotations

import contextlib
import json
import logging
import os
from pathlib import Path

from .models import InputDeviceConfig
from .paths import resolve_input_map_path

logger = logging.getLogger(__name__)

_COMMENT = (
    "Cyberdeck input map — edit this (from the TUI) to remap. cyberdeck-inputd hot-reloads on save."
)


class InputSettingsStore:
    """Load/save the input map. Shared by the TUI editor and the daemon."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or resolve_input_map_path()

    def load(self) -> InputDeviceConfig:
        """Return the stored config, or defaults if missing/invalid."""
        if not self.path.exists():
            return InputDeviceConfig()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return InputDeviceConfig.model_validate(raw)
        except (json.JSONDecodeError, OSError, ValueError) as exc:
            logger.warning("Invalid input-map at %s (%s); using defaults", self.path, exc)
            return InputDeviceConfig()

    def save(self, cfg: InputDeviceConfig) -> None:
        """Write *cfg* atomically so the daemon never hot-reloads a partial file.

        The temp file is created in the same directory as the target so the
        ``os.replace`` is a same-filesystem rename, and (with the deployed
        ``/etc/cyberdeck`` setgid + group ``cyberdeck``) the result stays
        group-writable for both the TUI user and the daemon user.
        """
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"_comment": _COMMENT, **cfg.model_dump()}
        payload = json.dumps(data, indent=2) + "\n"
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(payload, encoding="utf-8")
        # Group-writable so any member of the `cyberdeck` group (the daemon user
        # and the TUI user) can rewrite the map; the setgid /etc/cyberdeck dir
        # keeps the group correct. Best-effort: harmless on dev machines.
        with contextlib.suppress(OSError):
            os.chmod(tmp, 0o664)
        os.replace(tmp, self.path)
