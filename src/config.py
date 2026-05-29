# CyberDeckOS — Configuration Loader

"""YAML configuration loading with validation and optional hot-reload."""

from __future__ import annotations

import logging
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

    with open(path, "r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)

    if raw is None:
        raw = {}

    return Config.model_validate(raw)


def config_path_resolver() -> Path:
    """Resolve the configuration file path from environment or defaults.

    Search order:
        1. CYBERDECK_CONFIG environment variable
        2. ~/.config/cyberdeck/cyberdeck.yaml
        3. /etc/cyberdeck/cyberdeck.yaml
        4. Fallback to a bundled minimal config
    """
    import os

    if env_path := os.getenv("CYBERDECK_CONFIG"):
        return Path(env_path)

    xdg_config = Path.home() / ".config" / "cyberdeck" / "cyberdeck.yaml"
    if xdg_config.exists():
        return xdg_config

    system_path = Path("/etc/cyberdeck/cyberdeck.yaml")
    if system_path.exists():
        return system_path

    return xdg_config  # fallback for creation
