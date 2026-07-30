# CyberDeckOS — modular toolkit data

"""The 20 per-category YAML files must load, validate, and reproduce the tool
tree the app expects — id / label / exec / terminal for every tool.

The parity fixture ``tests/data/toolkit_parity.json`` is the golden tool tree.
It started as a snapshot of the old single-literal ``build_explore()`` output
(proving the YAML migration was lossless) and now tracks the curated set: seven
tools that cannot run in the deck's 45x12 terminal were removed and ``nethogs``
switched to text mode — see :data:`REMOVED_FOR_TERMINAL_SIZE` and
``test_removed_for_terminal_size``. If a future edit changes a command or drops
a tool, this test catches it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src import tooldata
from src.toolkit import build_explore

PARITY = Path(__file__).parent / "data" / "toolkit_parity.json"

# Tools removed because they refuse to run in the deck's 45x12 PTY (verified on
# the panel): each needs a terminal far larger than the 2.8" screen can show and
# has no small/text mode. A working sibling covers each capability.
REMOVED_FOR_TERMINAL_SIZE = {
    "net-iptraf",  # "requires 80x24" — covered by iftop + nethogs -t
    "system-btop",  # too small — covered by htop
    "files-ncdu",  # too small — disk usage via System > disks
    "gps-cgps",  # needs 80 cols — covered by gpsmon
    "forensics-testdisk",  # needs 24 lines (and destructive on a touch UI)
    "games-nsnake",  # needs 80x24
    "games-pacman4console",  # needs 29x32
}


@pytest.fixture
def parity() -> list[dict]:
    return json.loads(PARITY.read_text(encoding="utf-8"))


def test_build_explore_matches_the_frozen_tree(parity: list[dict]) -> None:
    """Every tool's id/label/exec/terminal is unchanged by the YAML migration."""
    got = {
        c.id: [
            {"id": t.id, "label": t.label, "exec": t.exec, "terminal": t.terminal} for t in c.items
        ]
        for c in build_explore()
    }
    want = {c["id"]: c["tools"] for c in parity}
    assert list(got) == list(want), "category set or order changed"
    for cid in want:
        assert got[cid] == want[cid], f"tools changed in category {cid}"


def test_every_category_and_tool_has_a_drawn_icon() -> None:
    """The whole point of the migration: a distinct glyph reaches every tile."""
    cats = build_explore()
    assert all(c.icon for c in cats), [c.id for c in cats if not c.icon]
    missing = [(c.id, t.id) for c in cats for t in c.items if not t.icon]
    assert not missing, missing


def test_categories_load_and_are_ordered() -> None:
    cats = tooldata.load_categories()
    assert len(cats) == 20
    orders = [c.order for c in cats]
    assert orders == sorted(orders)
    assert sum(len(c.tools) for c in cats) == 144


EXAMPLE_TOOLS = {"web-commix", "passwords-hashidentifier", "sniff-mitmproxy"}


def test_example_tools_stay_in_data_but_build_no_tile() -> None:
    """`example: true` tools load (kept in the YAML) but never reach the menu."""
    from src.toolkit import build_explore

    in_data = {f"{c.id}-{t.id}" for c in tooldata.load_categories() for t in c.tools}
    assert in_data >= EXAMPLE_TOOLS, EXAMPLE_TOOLS - in_data  # still defined
    in_menu = {t.id for c in build_explore() for t in c.items}
    assert EXAMPLE_TOOLS.isdisjoint(in_menu), EXAMPLE_TOOLS & in_menu  # no tile


def test_removed_for_terminal_size() -> None:
    """The 45x12-incompatible tools are gone and nethogs runs in text mode."""
    cats = tooldata.load_categories()
    ids = {f"{c.id}-{t.id}" for c in cats for t in c.tools}
    assert REMOVED_FOR_TERMINAL_SIZE.isdisjoint(ids), REMOVED_FOR_TERMINAL_SIZE & ids
    net = next(c for c in cats if c.id == "net")
    nethogs = next(t for t in net.tools if t.id == "nethogs")
    assert nethogs.exec == "nethogs -t"  # trace mode, not the ncurses UI


def test_capture_mode_wraps_bash_interactive_does_not() -> None:
    cats = {c.id: c for c in tooldata.load_categories()}
    nmap = next(t for t in cats["recon"].tools if t.id == "nmap")
    assert nmap.mode == "capture"
    assert nmap.spec == ('bash -c "nmap -sn 192.168.1.0/24"', False)
    htop = next(t for t in cats["system"].tools if t.id == "htop")
    assert htop.mode == "interactive"
    assert htop.spec == ("htop", True)


def test_root_prefix_is_data_not_string() -> None:
    """`root: true` factors sudo out of exec but restores it in the command."""
    cats = {c.id: c for c in tooldata.load_categories()}
    netd = next(t for t in cats["recon"].tools if t.id == "netdiscover")
    assert netd.root is True
    assert not netd.exec.startswith("sudo ")
    assert netd.command == "sudo netdiscover"
    assert netd.spec == ("sudo netdiscover", True)


def test_every_tool_has_an_about_blurb() -> None:
    cats = tooldata.load_categories()
    missing = [(c.id, t.id) for c in cats for t in c.tools if not t.about.strip()]
    assert not missing, missing


def test_duplicate_tool_id_in_a_category_is_rejected() -> None:
    with pytest.raises(ValueError, match="duplicate tool id"):
        tooldata.ToolCategory.model_validate(
            {
                "id": "x",
                "label": "X",
                "tools": [
                    {"id": "a", "label": "A", "exec": "a"},
                    {"id": "a", "label": "A2", "exec": "a2"},
                ],
            }
        )
