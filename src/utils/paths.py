import os
import shutil
from pathlib import Path


def get_config_dir() -> Path:
    """Return the CyberDeckOS configuration directory (create if missing)."""
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    if xdg_config:
        path = Path(xdg_config) / "cyberdeck"
    else:
        path = Path.home() / ".config" / "cyberdeck"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_data_dir() -> Path:
    """Return the CyberDeckOS data directory (create if missing)."""
    xdg_data = os.environ.get("XDG_DATA_HOME")
    if xdg_data:
        path = Path(xdg_data) / "cyberdeck"
    else:
        path = Path.home() / ".local" / "share" / "cyberdeck"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_assets_dir(config_path: Path | None = None) -> Path:
    """Return the assets directory.

    If *config_path* is provided, returns its parent directory.
    Otherwise returns the default assets directory under the data dir.
    """
    if config_path is not None:
        return config_path.parent
    return get_data_dir() / "assets"


def resolve_exec_path(command: str) -> Path | None:
    """Resolve an executable path.

    If *command* is an absolute path, return it directly.
    Otherwise search PATH via ``shutil.which``.
    Returns ``None`` if the executable cannot be found.
    """
    if not command:
        return None
    cmd_path = Path(command)
    if cmd_path.is_absolute():
        return cmd_path
    found = shutil.which(command)
    if found is None:
        return None
    return Path(found)
