# Tests — fb HMI deck actions: power + net-mode command builders and exec

from __future__ import annotations

import pytest

from src.fb import deck_actions


def test_power_command() -> None:
    assert deck_actions.power_command("reboot") == ["systemctl", "reboot"]
    assert deck_actions.power_command("poweroff") == ["systemctl", "poweroff"]


def test_power_command_rejects_unknown() -> None:
    with pytest.raises(ValueError, match="unknown power action"):
        deck_actions.power_command("rm -rf")


def test_power_exec_uses_injected_runner() -> None:
    calls: list[list[str]] = []
    deck_actions.power_exec("reboot", runner=calls.append)
    assert calls == [["systemctl", "reboot"]]


def test_net_script_covers_every_mode() -> None:
    for mode in ("hotspot", "share", "bridge", "stop"):
        script = deck_actions.net_script(mode)
        assert isinstance(script, str) and script.strip()  # a real script for each


def test_net_exec_runs_script_detached() -> None:
    calls: list[list[str]] = []
    deck_actions.net_exec("hotspot", runner=calls.append)
    assert len(calls) == 1
    argv = calls[0]
    assert argv[:2] == ["bash", "-c"] and argv[2].strip()


def test_unknown_net_mode_falls_through_to_stop() -> None:
    # An unrecognised mode must not raise — it maps to the stop script.
    assert deck_actions.net_script("bogus").strip()
