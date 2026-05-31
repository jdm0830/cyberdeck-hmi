"""Tests for config loading and the hot-reload watcher (TEST-06)."""

from __future__ import annotations

import asyncio

import pytest

from src.config import load_config, watch_config


def test_load_config_missing(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path / "nope.yaml")


def test_load_config_empty(tmp_path):
    p = tmp_path / "empty.yaml"
    p.write_text("", encoding="utf-8")
    cfg = load_config(p)
    assert cfg.meta == {}


@pytest.mark.asyncio
async def test_watch_config_reloads_on_change(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("meta:\n  name: Before\n", encoding="utf-8")

    received = []
    task = asyncio.create_task(watch_config(p, received.append))
    try:
        # Let the watcher capture the baseline mtime (poll interval is 1s).
        await asyncio.sleep(1.3)
        p.write_text("meta:\n  name: After\n", encoding="utf-8")

        # Wait for the change to be picked up.
        for _ in range(40):
            await asyncio.sleep(0.1)
            if received:
                break
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert received, "callback was never invoked on file change"
    assert received[-1].meta["name"] == "After"


@pytest.mark.asyncio
async def test_watch_config_tolerates_missing_then_appears(tmp_path):
    """A missing config is not fatal: the watcher waits, then loads it when
    the file appears (regression — it used to raise FileNotFoundError and crash
    the app's config-watcher worker)."""
    p = tmp_path / "later.yaml"  # does NOT exist yet

    received = []
    task = asyncio.create_task(watch_config(p, received.append))
    try:
        # Watcher should be politely waiting, not raised out.
        await asyncio.sleep(1.3)
        assert not task.done(), "watcher exited on a missing file"
        assert not received

        # File shows up after boot -> should be loaded and pushed to callback.
        p.write_text("meta:\n  name: Appeared\n", encoding="utf-8")
        for _ in range(40):
            await asyncio.sleep(0.1)
            if received:
                break
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert received, "callback never fired for a config that appeared later"
    assert received[-1].meta["name"] == "Appeared"


@pytest.mark.asyncio
async def test_watch_config_cancellable(tmp_path):
    """Cancelling the watcher (as the app does on shutdown) exits cleanly."""
    p = tmp_path / "c.yaml"
    p.write_text("meta:\n  name: X\n", encoding="utf-8")
    task = asyncio.create_task(watch_config(p, lambda _cfg: None))
    await asyncio.sleep(0.1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
