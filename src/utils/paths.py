import os
import shlex
import shutil
from pathlib import Path

# Prefixes that aren't the real tool when they lead a command.
_WRAPPER_CMDS = {"sudo", "doas", "env", "nice", "stdbuf", "exec"}
_SHELLS = {"sh", "bash", "zsh", "dash"}


def extract_executable(command: str) -> str | None:
    """Return the *primary* executable a command string will run.

    Skips ``sudo``/``env``/``VAR=val`` prefixes and unwraps ``bash -c "<script>"``
    to find the real tool. Returns ``None`` if it can't be determined (malformed
    quoting, empty, or a bare shell builtin).
    """
    try:
        toks = shlex.split(command)
    except ValueError:
        return None

    i = 0
    while i < len(toks):
        tok = toks[i]
        if tok in _WRAPPER_CMDS:
            i += 1
            continue
        # Skip leading FOO=bar environment assignments.
        head = tok.split("=", 1)[0]
        if "=" in tok and head.isidentifier():
            i += 1
            continue
        break
    if i >= len(toks):
        return None

    tok = toks[i]
    if Path(tok).name in _SHELLS:
        # Unwrap "sh -c '<script>'" → inspect the script's first command.
        for j in range(i + 1, len(toks)):
            if toks[j] in ("-c", "-lc", "-ic", "-lic"):
                return extract_executable(toks[j + 1]) if j + 1 < len(toks) else None
        return tok  # interactive shell with no -c: the shell is the tool
    return tok


def is_command_available(command: str) -> bool:
    """Whether the command's primary executable exists on this system.

    Unknown/undeterminable commands are treated as *available* (don't hide them).
    """
    exe = extract_executable(command)
    if not exe:
        return True
    return resolve_exec_path(exe) is not None


def get_config_dir() -> Path:
    """Return the CyberDeckOS configuration directory (create if missing)."""
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg_config) if xdg_config else Path.home() / ".config"
    path = base / "cyberdeck"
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
