# CyberDeck framebuffer HMI — deck-side action handlers (power, net modes)

"""Execute the non-navigation actions the HMI fires, on the real deck.

The runtime keeps navigation/pagination/terminal logic; anything that changes
system state is routed here so it stays a thin, testable, deck-only layer:

- ``pow:reboot`` / ``pow:poweroff`` → :func:`power_exec` (behind a confirm dialog).
- ``net:hotspot`` / ``share`` / ``bridge`` / ``stop`` → :func:`net_exec`, which
  builds the same shell script the Textual UI used (:mod:`src.services.network_modes`)
  and runs it detached (behind a confirm dialog — it can drop the link).

The command *builders* are pure (:func:`power_command`, :func:`net_script`) so
they unit-test without touching the system; the ``_exec`` wrappers spawn via an
injectable ``runner`` (default: a detached subprocess).
"""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Callable

logger = logging.getLogger(__name__)

Runner = Callable[[list[str]], None]

_POWER = ("reboot", "poweroff")

# fb screen action suffix -> network_modes.build_script mode
_NET_MODE = {
    "hotspot": "hotspot",
    "share": "share",
    "bridge": "bridge-sniff",
    "stop": "stop",  # any non-matching mode falls through to stop_script()
}


def _spawn(argv: list[str]) -> None:
    """Fire-and-forget in its own session so the HMI loop is never blocked."""
    subprocess.Popen(argv, start_new_session=True)  # noqa: S603


# ── power ────────────────────────────────────────────────────────────────────


def power_command(what: str) -> list[str]:
    """The argv for a power action (``reboot`` / ``poweroff``); raises on unknown."""
    if what not in _POWER:
        raise ValueError(f"unknown power action: {what!r}")
    return ["systemctl", what]


def power_exec(what: str, *, runner: Runner | None = None) -> None:
    """Run the power action (deck is root, so ``systemctl reboot/poweroff``)."""
    argv = power_command(what)
    logger.info("power: %s", " ".join(argv))
    (runner or _spawn)(argv)


# ── network modes ────────────────────────────────────────────────────────────


def net_script(mode: str) -> str:
    """Build the shell script for a net mode, discovering interfaces (best-effort)."""
    from src.services import network_modes as nm

    eths = nm.list_ethernet_ifaces() or ["(none)"]
    wlans = nm.list_wifi_ifaces() or ["(none)"]
    return nm.build_script(
        _NET_MODE.get(mode, "stop"),
        wlan=wlans[0],
        eth_a=eths[0],
        eth_b=eths[1] if len(eths) > 1 else "(none)",
        uplink_lan=eths[0],
    )


def net_exec(mode: str, *, runner: Runner | None = None) -> None:
    """Run a net-mode script detached (it reconfigures networking)."""
    logger.info("net mode: %s", mode)
    (runner or _spawn)(["bash", "-c", net_script(mode)])
