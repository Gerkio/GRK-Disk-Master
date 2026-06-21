"""Tests for scan_state — the pause/resume checkpoint persistence layer.

The module resolves its storage dir from ``%APPDATA%`` at call time, so each
test redirects APPDATA at a temporary directory.
"""
from __future__ import annotations

import json

import pytest

import scan_state


@pytest.fixture(autouse=True)
def _isolate_appdata(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    return tmp_path


def _make_state(index: int = 0, started: float = 1000.0, status: str = "paused") -> dict:
    return {
        "disk": {"index": index, "model": "TestDisk", "size": 1_000_000},
        "config": {
            "start_byte": 0,
            "end_byte": 1_000_000,
            "allowed_types": ["JPEG"],
            "n_workers": 2,
            "block_mb": 4,
        },
        "progress": {
            "bytes_read": 512_000,
            "files_found": 3,
            "started": started,
            "elapsed_s": 12.5,
        },
        "found": [{"offset": 1024, "type": "JPEG", "size": 2048}],
        "status": status,
    }


def test_make_path_uses_index_and_started(tmp_path):
    path = scan_state.make_path(2, 1234.9)
    assert path.endswith("2_1234.json")
    assert "GRKDataRecovery" in path and "scans" in path


def test_save_then_load_roundtrip():
    state = _make_state()
    path = scan_state.save(state)
    assert path is not None

    loaded = scan_state.load(path)
    assert loaded is not None
    assert loaded["version"] == scan_state.VERSION
    assert loaded["disk"]["index"] == 0
    assert loaded["progress"]["files_found"] == 3
    assert loaded["status"] == "paused"


def test_save_sets_default_version():
    state = _make_state()
    assert "version" not in state
    path = scan_state.save(state)
    with open(path, encoding="utf-8") as f:
        on_disk = json.load(f)
    assert on_disk["version"] == scan_state.VERSION


def test_load_rejects_wrong_version(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"version": 999, "disk": {}}), encoding="utf-8")
    assert scan_state.load(str(bad)) is None


def test_load_missing_file_returns_none(tmp_path):
    assert scan_state.load(str(tmp_path / "does_not_exist.json")) is None


def test_load_corrupt_json_returns_none(tmp_path):
    bad = tmp_path / "corrupt.json"
    bad.write_text("{not valid json", encoding="utf-8")
    assert scan_state.load(str(bad)) is None


def test_list_for_disk_filters_by_index():
    scan_state.save(_make_state(index=0, started=1000))
    scan_state.save(_make_state(index=0, started=1001))
    scan_state.save(_make_state(index=1, started=1002))

    assert len(scan_state.list_for_disk()) == 3
    assert len(scan_state.list_for_disk(0)) == 2
    assert len(scan_state.list_for_disk(1)) == 1


def test_list_for_disk_summary_fields():
    scan_state.save(_make_state(index=0, started=1000))
    (entry,) = scan_state.list_for_disk(0)
    assert entry["disk_index"] == 0
    assert entry["disk_model"] == "TestDisk"
    assert entry["files_found"] == 3
    assert entry["status"] == "paused"
    assert "path" in entry and "mtime" in entry


def test_delete_removes_file():
    path = scan_state.save(_make_state())
    assert scan_state.delete(path) is True
    assert scan_state.load(path) is None
    # Deleting again is a no-op failure, not an exception.
    assert scan_state.delete(path) is False


def test_prune_keeps_only_max_keep():
    for i in range(8):
        scan_state.save(_make_state(index=0, started=1000 + i))
    assert len(scan_state.list_for_disk()) == 8

    scan_state.prune(max_keep=3)
    assert len(scan_state.list_for_disk()) == 3
