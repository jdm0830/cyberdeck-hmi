# CyberDeckOS — modular toolkit data

"""The 20 per-category YAML files must load, validate, and reproduce the tool
tree the app was built against — losslessly, before any icon polish counts.

The parity fixture ``tests/data/toolkit_parity.json`` is a snapshot of the old
single-literal ``build_explore()`` output (id / label / exec / terminal for every
tool). If a future edit to a ``toolkit/*.yaml`` changes a command or drops a
tool, this test catches it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src import tooldata
from src.toolkit import build_explore

PARITY = Path(__file__).parent / "data" / "toolkit_parity.json"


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
    assert sum(len(c.tools) for c in cats) == 151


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
