# Tests — per-tool command memory: recall, eviction, and never blocking a run

from __future__ import annotations

from pathlib import Path

import pytest

from src.services.command_history import (
    MAX_ENTRIES,
    CommandHistory,
    CommandHistoryStore,
    resolve_history_path,
)


@pytest.fixture
def store(tmp_path: Path) -> CommandHistoryStore:
    return CommandHistoryStore(tmp_path / "command-history.json")


def test_nothing_remembered_yet_reads_as_none(store: CommandHistoryStore) -> None:
    assert store.recall("recon:nmap") is None
    assert not store.path.exists()  # a read must not create the file


def test_a_remembered_command_comes_back(store: CommandHistoryStore) -> None:
    store.remember("recon:nmap", "nmap -sV 10.0.0.0/24")
    assert store.recall("recon:nmap") == "nmap -sV 10.0.0.0/24"


def test_tools_are_remembered_independently(store: CommandHistoryStore) -> None:
    store.remember("recon:nmap", "nmap -sV")
    store.remember("wifi:airodump", "airodump-ng wlan0")
    assert store.recall("recon:nmap") == "nmap -sV"
    assert store.recall("wifi:airodump") == "airodump-ng wlan0"


def test_rerunning_a_tool_replaces_its_entry(store: CommandHistoryStore) -> None:
    store.remember("recon:nmap", "nmap -sV")
    store.remember("recon:nmap", "nmap -sV -p-")
    assert store.recall("recon:nmap") == "nmap -sV -p-"
    assert len(store.load().last) == 1


def test_the_file_is_bounded_and_evicts_the_stalest(store: CommandHistoryStore) -> None:
    """A long-lived deck must not grow this without limit."""
    for i in range(MAX_ENTRIES + 5):
        store.remember(f"cat:tool{i}", f"run {i}")
    history = store.load()
    assert len(history.last) == MAX_ENTRIES
    assert "cat:tool0" not in history.last  # the oldest went
    assert store.recall(f"cat:tool{MAX_ENTRIES + 4}") == f"run {MAX_ENTRIES + 4}"


def test_reuse_saves_an_entry_from_eviction(store: CommandHistoryStore) -> None:
    store.remember("recon:nmap", "nmap -sV")
    for i in range(MAX_ENTRIES):
        store.remember(f"cat:tool{i}", f"run {i}")
        store.remember("recon:nmap", "nmap -sV")  # kept in use throughout
    assert store.recall("recon:nmap") == "nmap -sV"


def test_a_corrupt_file_costs_the_history_not_the_hmi(store: CommandHistoryStore) -> None:
    store.path.write_text("{ this is not json")
    assert store.recall("recon:nmap") is None
    store.remember("recon:nmap", "nmap -sV")  # and it recovers by overwriting
    assert store.recall("recon:nmap") == "nmap -sV"


def test_a_file_of_the_wrong_shape_is_rejected(store: CommandHistoryStore) -> None:
    store.path.write_text('{"last": "not a mapping"}')
    assert store.recall("recon:nmap") is None


def test_an_unwritable_store_does_not_stop_a_run(tmp_path: Path) -> None:
    """Persisting is a convenience; failing to persist must never raise."""
    store = CommandHistoryStore(tmp_path / "nope" / "x.json")
    store.save = _raise_oserror  # type: ignore[method-assign]
    store.remember("recon:nmap", "nmap -sV")  # must not propagate


def _raise_oserror(_history: CommandHistory) -> None:
    raise OSError("read-only filesystem")


def test_the_write_is_atomic(store: CommandHistoryStore) -> None:
    store.remember("recon:nmap", "nmap -sV")
    assert store.path.exists()
    assert not store.path.with_suffix(".json.tmp").exists()  # the temp file is renamed away


def test_the_path_honours_the_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CYBERDECK_CMD_HISTORY", str(tmp_path / "elsewhere.json"))
    assert resolve_history_path() == tmp_path / "elsewhere.json"


def test_it_is_not_kept_in_prefs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A usage trail (it names hosts) doesn't belong in the settings file."""
    monkeypatch.setenv("CYBERDECK_CMD_HISTORY", str(tmp_path / "history.json"))
    monkeypatch.setenv("CYBERDECK_PREFS", str(tmp_path / "prefs.json"))
    from src.services.prefs import PrefsStore

    CommandHistoryStore().remember("recon:nmap", "nmap 10.0.0.1")
    PrefsStore().save(PrefsStore().load())
    assert "10.0.0.1" not in (tmp_path / "prefs.json").read_text()
