# CyberDeckOS — Configuration Loader

"""YAML configuration loading with validation and optional hot-reload."""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Callable
from pathlib import Path

import yaml

from .models import Config

logger = logging.getLogger(__name__)


def load_config(path: str | Path) -> Config:
    """Load and validate cyberdeck.yaml into a Config instance.

    Args:
        path: Filesystem path to the YAML configuration file.

    Returns:
        Validated Config model.

    Raises:
        FileNotFoundError: If the configuration file does not exist.
        yaml.YAMLError: If the file is not valid YAML.
        ValidationError: If the YAML does not match the expected schema.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {path}")

    with open(path, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)

    if raw is None:
        raw = {}

    return Config.model_validate(raw)


async def watch_config(path: str | Path, callback: Callable[[Config], None]) -> None:
    """Watch a configuration file for changes and reload on modification.

    Polls the filesystem via ``os.stat()`` every second. When the file's
    modification time changes the file is reloaded and *callback* is invoked
    with the new validated :class:`Config`.

    Intended to be run as a Textual worker (``app.run_worker``): cancelling the
    worker raises :class:`asyncio.CancelledError` out of the ``asyncio.sleep``
    below — which is *not* caught here — so the loop exits cleanly on app
    shutdown.

    Args:
        path: Filesystem path to the YAML configuration file.
        callback: Callable accepting a single :class:`Config` argument.

    Raises:
        FileNotFoundError: If the configuration file does not exist.
        ValidationError: If the reloaded YAML does not match the expected schema.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {path}")

    last_mtime: float | None = None

    while True:
        try:
            stat = os.stat(path)
            current_mtime = stat.st_mtime
        except OSError as exc:
            logger.warning("Failed to stat config file %s: %s", path, exc)
            await asyncio.sleep(1)
            continue

        if last_mtime is None:
            last_mtime = current_mtime
        elif current_mtime != last_mtime:
            logger.info("Config file changed (%s), reloading...", path)
            try:
                new_config = load_config(path)
            except Exception as exc:
                logger.error("Failed to reload config: %s", exc)
            else:
                last_mtime = current_mtime
                try:
                    callback(new_config)
                except Exception as exc:
                    logger.error(
                        "Config reload callback raised %s: %s",
                        type(exc).__name__,
                        exc,
                    )

        await asyncio.sleep(1)


def config_path_resolver() -> Path:
    """Resolve the configuration file path from environment or defaults.

    Search order:
        1. CYBERDECK_CONFIG environment variable
        2. ~/.config/cyberdeck/cyberdeck.yaml
        3. /etc/cyberdeck/cyberdeck.yaml
        4. Fallback to a bundled minimal config
    """
    if env_path := os.getenv("CYBERDECK_CONFIG"):
        return Path(env_path)

    xdg_config = Path.home() / ".config" / "cyberdeck" / "cyberdeck.yaml"
    if xdg_config.exists():
        return xdg_config

    system_path = Path("/etc/cyberdeck/cyberdeck.yaml")
    if system_path.exists():
        return system_path

    return xdg_config  # fallback for creation
