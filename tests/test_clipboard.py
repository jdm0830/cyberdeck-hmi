"""Unit tests for the in-app clipboard: dedup, cap, recency, persistence."""

from __future__ import annotations

from src.services.clipboard import MAX_ENTRIES, Clipboard, ClipboardStore


def _clip(tmp_path):
    return Clipboard(ClipboardStore(tmp_path / "clip.json"))


def test_add_detects_kind_and_sets_current(tmp_path):
    clip = _clip(tmp_path)
    clip.add("192.168.1.1")
    assert clip.current.value == "192.168.1.1"
    assert clip.current.kind == "ipv4"


def test_explicit_kind_is_kept(tmp_path):
    clip = _clip(tmp_path)
    clip.add("anything", "text")
    assert clip.current.kind == "text"


def test_dedup_moves_existing_to_top(tmp_path):
    clip = _clip(tmp_path)
    clip.add("a")
    clip.add("b")
    clip.add("a")
    assert [e.value for e in clip.entries] == ["a", "b"]


def test_cap_evicts_oldest(tmp_path):
    clip = _clip(tmp_path)
    for i in range(MAX_ENTRIES + 10):
        clip.add(f"v{i}")
    assert len(clip.entries) == MAX_ENTRIES
    assert clip.entries[0].value == f"v{MAX_ENTRIES + 9}"
    assert all(e.value != "v0" for e in clip.entries)


def test_recent_limits_and_orders(tmp_path):
    clip = _clip(tmp_path)
    for i in range(10):
        clip.add(f"v{i}")
    assert len(clip.recent()) == 5
    assert clip.recent(3)[0].value == "v9"


def test_blank_values_ignored(tmp_path):
    clip = _clip(tmp_path)
    clip.add("   ")
    assert clip.entries == []


def test_persistence_survives_reload(tmp_path):
    path = tmp_path / "clip.json"
    first = Clipboard(ClipboardStore(path))
    first.add("10.0.0.1")
    first.add("host.example.com")

    reloaded = Clipboard(ClipboardStore(path))
    assert [e.value for e in reloaded.entries] == ["host.example.com", "10.0.0.1"]
    assert reloaded.current.kind == "hostname"


def test_clear_empties_and_persists(tmp_path):
    path = tmp_path / "clip.json"
    clip = Clipboard(ClipboardStore(path))
    clip.add("x")
    clip.clear()
    assert clip.entries == []
    assert Clipboard(ClipboardStore(path)).entries == []


def test_corrupt_store_starts_empty(tmp_path):
    path = tmp_path / "clip.json"
    path.write_text("{ not json", encoding="utf-8")
    assert Clipboard(ClipboardStore(path)).entries == []
