# CyberDeckOS — VPN / Tailscale Service

"""Wrap the ``tailscale`` CLI for the VPN controls screen.

Status is read from ``tailscale status --json`` and parsed for the backend state
(``Running`` / ``Stopped`` / ``NeedsLogin`` …) plus this node's tailnet IP. The
``tailscale`` binary is often *absent* on a dev box, so every call guards with
:func:`shutil.which` and degrades gracefully — callers get an explicit
``available=False`` status instead of an exception. Connect / Disconnect are run
elsewhere (via a pushed TerminalScreen) using the command strings exposed here.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass

TAILSCALE_BIN = "tailscale"

UP_COMMAND = "sudo tailscale up"
DOWN_COMMAND = "sudo tailscale down"


@dataclass(frozen=True)
class VpnStatus:
    """Parsed snapshot of the tailscale backend."""

    available: bool  # is the tailscale binary present / status readable?
    backend_state: str = "Unknown"  # Running | Stopped | NeedsLogin | NoState | …
    self_ip: str = ""  # first tailnet IP of this node, if any
    hostname: str = ""  # this node's tailnet hostname, if any
    note: str = ""  # human-facing explanation when unavailable

    @property
    def connected(self) -> bool:
        return self.backend_state == "Running"


def is_installed() -> bool:
    """True if the ``tailscale`` binary is on ``$PATH``."""
    return shutil.which(TAILSCALE_BIN) is not None


def parse_status(raw: str) -> VpnStatus:
    """Parse the JSON emitted by ``tailscale status --json``.

    Returns an ``available=False`` status when the payload is empty or not valid
    JSON, so a malformed CLI response never crashes the screen.
    """
    raw = (raw or "").strip()
    if not raw:
        return VpnStatus(available=False, note="no status output")
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return VpnStatus(available=False, note="unparseable status output")
    if not isinstance(data, dict):
        return VpnStatus(available=False, note="unexpected status format")

    backend_state = str(data.get("BackendState") or "Unknown")

    self_node = data.get("Self")
    self_ip = ""
    hostname = ""
    if isinstance(self_node, dict):
        ips = self_node.get("TailscaleIPs")
        if isinstance(ips, list) and ips:
            self_ip = str(ips[0])
        hostname = str(self_node.get("HostName") or "")

    return VpnStatus(
        available=True,
        backend_state=backend_state,
        self_ip=self_ip,
        hostname=hostname,
    )


def read_status(timeout: float = 5.0) -> VpnStatus:
    """Run ``tailscale status --json`` and parse it.

    Guards for a missing binary and for any subprocess failure; in both cases an
    ``available=False`` status with an explanatory note is returned rather than
    raising.
    """
    if not is_installed():
        return VpnStatus(available=False, note="tailscale not installed")
    try:
        proc = subprocess.run(
            [TAILSCALE_BIN, "status", "--json"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return VpnStatus(available=False, note=f"tailscale status failed: {exc}")

    if proc.returncode != 0 and not proc.stdout.strip():
        msg = proc.stderr.strip() or f"exit code {proc.returncode}"
        return VpnStatus(available=False, note=f"tailscale status failed: {msg}")

    return parse_status(proc.stdout)
