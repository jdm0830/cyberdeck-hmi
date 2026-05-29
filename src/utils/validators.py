import os
import re


def is_valid_hex_color(color: str) -> bool:
    """Return True if *color* is a valid hex colour (``#RGB`` or ``#RRGGBB``)."""
    if not isinstance(color, str) or not color.startswith("#"):
        return False
    digits = color[1:]
    return bool(
        len(digits) in (3, 6) and all(ch in "0123456789abcdefABCDEF" for ch in digits)
    )


def expand_env_vars(value: str) -> str:
    """Replace ``${VAR}`` or ``$VAR`` substrings with the corresponding
    environment variable value (empty string if not set).
    """
    # Expand ${VAR} first, then $VAR
    result = re.sub(r"\$\{([^}]+)\}", lambda m: os.environ.get(m.group(1), ""), value)
    result = re.sub(r"\$([A-Za-z_][A-Za-z0-9_]*)", lambda m: os.environ.get(m.group(1), ""), result)
    return result


def parse_resolution(res: str) -> tuple[int, int]:
    """Parse a resolution string such as ``"480x320"`` into ``(width, height)``.

    Raises ValueError if the format is invalid.
    """
    if not isinstance(res, str):
        raise ValueError("Resolution must be a string")
    parts = res.lower().split("x")
    if len(parts) != 2:
        raise ValueError(f"Invalid resolution format: {res!r}")
    try:
        width = int(parts[0])
        height = int(parts[1])
    except ValueError as exc:
        raise ValueError(f"Invalid resolution format: {res!r}") from exc
    return width, height
