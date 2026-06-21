"""Tests for async_reader — the block-iterating disk readers.

The synchronous fallback (``_SyncReader``) is fully exercised against a
temp file on every platform. The OVERLAPPED ``AsyncDiskReader`` is also
exercised against a temp file, but only where pywin32 is available.
"""
from __future__ import annotations

import threading

import pytest

import async_reader

PATTERN = bytes(i % 256 for i in range(10_000))


@pytest.fixture
def disk_file(tmp_path):
    p = tmp_path / "disk.bin"
    p.write_bytes(PATTERN)
    return str(p)


class TestSyncReader:
    def test_full_read_reassembles(self, disk_file):
        reader = async_reader._SyncReader(disk_file, 0, len(PATTERN), block_size=4096)
        blocks = list(reader.iter_blocks())
        offsets = [off for off, _ in blocks]
        assert offsets == [0, 4096, 8192]
        assert b"".join(data for _, data in blocks) == PATTERN
        reader.close()

    def test_block_count_for_small_blocks(self, disk_file):
        reader = async_reader._SyncReader(disk_file, 0, len(PATTERN), block_size=1000)
        blocks = list(reader.iter_blocks())
        assert len(blocks) == 10
        assert all(len(data) == 1000 for _, data in blocks)

    def test_subrange(self, disk_file):
        reader = async_reader._SyncReader(disk_file, 100, 250, block_size=4096)
        blocks = list(reader.iter_blocks())
        assert len(blocks) == 1
        offset, data = blocks[0]
        assert offset == 100
        assert data == PATTERN[100:250]

    def test_cancel_flag_yields_nothing(self, disk_file):
        cancel = threading.Event()
        cancel.set()
        reader = async_reader._SyncReader(disk_file, 0, len(PATTERN), block_size=4096)
        assert list(reader.iter_blocks(cancel_flag=cancel)) == []

    def test_close_is_idempotent(self, disk_file):
        reader = async_reader._SyncReader(disk_file, 0, 10, block_size=4096)
        reader.close()
        reader.close()  # must not raise


class TestFactory:
    def test_is_async_available_returns_bool(self):
        assert isinstance(async_reader.is_async_available(), bool)

    def test_make_reader_exposes_iter_blocks(self, disk_file):
        reader = async_reader.make_reader(disk_file, 0, len(PATTERN), block_size=4096)
        assert hasattr(reader, "iter_blocks")
        assert hasattr(reader, "open")
        assert hasattr(reader, "close")


class TestAsyncDiskReader:
    def test_overlapped_read_reassembles(self, disk_file):
        if not async_reader.is_async_available():
            pytest.skip("pywin32 not available")
        reader = async_reader.AsyncDiskReader(
            disk_file, 0, len(PATTERN), block_size=4096, queue_depth=4
        )
        reader.open()
        try:
            blocks = list(reader.iter_blocks())
        finally:
            reader.close()
        # Offsets are sector-aligned and issued in order.
        assert [off for off, _ in blocks][:3] == [0, 4096, 8192]
        assert b"".join(data for _, data in blocks) == PATTERN

    def test_constructor_requires_win32(self, disk_file, monkeypatch):
        monkeypatch.setattr(async_reader, "_HAS_WIN32", False)
        with pytest.raises(RuntimeError):
            async_reader.AsyncDiskReader(disk_file, 0, 10, block_size=4096)
