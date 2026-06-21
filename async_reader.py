"""
Asynchronous disk reader using Win32 OVERLAPPED I/O.

Why this exists: the synchronous `open(...).read(N)` path issues one read at a
time and waits for it to complete before issuing the next. Modern SSDs and
NVMe drives can serve multiple I/O requests in parallel; keeping ≥4 reads
in flight typically doubles throughput on consumer SSDs.

The standard library doesn't expose true async file I/O on Windows, so we
use `win32file.ReadFile` with a `pywintypes.OVERLAPPED` struct via pywin32
(already a project dependency). If pywin32 isn't available at runtime
the module exposes a synchronous fallback so the engine still works.

Constraints:
- Reads are issued at sector-aligned offsets (LBA*512). Our minimum block
  size is 4 MB, naturally aligned.
- Block size should be a multiple of the sector size; we round up.
- We keep `queue_depth` reads in flight; FIFO completion (wait on the oldest
  first) preserves rough offset order for downstream skip-past logic.
"""
from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

SECTOR_SIZE = 512


# Detect win32 availability lazily so importing this module doesn't crash
# on systems where pywin32 is missing.
try:
    import pywintypes
    import win32event
    import win32file
    _HAS_WIN32 = True
except Exception:
    _HAS_WIN32 = False


class _SyncReader:
    """Fallback: standard open() + sequential reads. Preserves the same
    iter_blocks() contract as AsyncDiskReader so callers don't branch."""

    def __init__(self, disk_path: str, start: int, end: int,
                 block_size: int, queue_depth: int = 1):
        self._path = disk_path
        self._start = start
        self._end = end
        self._block_size = block_size
        self._fh: Any = None

    def open(self):
        self._fh = open(self._path, 'rb')

    def close(self):
        if self._fh:
            try: self._fh.close()
            except Exception: pass
            self._fh = None

    def iter_blocks(self, cancel_flag=None,
                    pause_flag=None) -> Iterator[tuple[int, bytes]]:
        if self._fh is None:
            self.open()
        pos = self._start
        try:
            self._fh.seek(pos)
        except OSError:
            return
        while pos < self._end:
            if cancel_flag and cancel_flag.is_set():
                break
            if pause_flag is not None:
                while pause_flag.is_set():
                    if cancel_flag and cancel_flag.is_set():
                        break
                    time.sleep(0.1)
                if cancel_flag and cancel_flag.is_set():
                    break
            to_read = min(self._block_size, self._end - pos)
            try:
                data = self._fh.read(to_read)
            except OSError:
                pos += self._block_size
                continue
            if not data:
                break
            yield (pos, data)
            pos += len(data)


class AsyncDiskReader:
    """OVERLAPPED reader. Keeps `queue_depth` reads pending on the drive
    and yields completed (offset, bytes) tuples in FIFO order."""

    def __init__(self, disk_path: str, start: int, end: int,
                 block_size: int, queue_depth: int = 4):
        if not _HAS_WIN32:
            raise RuntimeError('pywin32 not available')
        # Sector-align start
        self._start = (max(0, start) // SECTOR_SIZE) * SECTOR_SIZE
        self._end = max(self._start, end)
        # Round block_size to sector multiple
        bs = max(SECTOR_SIZE, int(block_size))
        self._block_size = ((bs + SECTOR_SIZE - 1) // SECTOR_SIZE) * SECTOR_SIZE
        self._depth = max(1, queue_depth)
        self._handle = None
        self._path = disk_path

    def open(self):
        # OVERLAPPED + buffered (no FILE_FLAG_NO_BUFFERING — we don't want to
        # impose strict alignment requirements on the buffer pointer; the OS
        # will gladly cache for us and reads remain fast on sequential access).
        self._handle = win32file.CreateFile(
            self._path,
            win32file.GENERIC_READ,
            win32file.FILE_SHARE_READ | win32file.FILE_SHARE_WRITE,
            None,
            win32file.OPEN_EXISTING,
            win32file.FILE_FLAG_OVERLAPPED,
            None)

    def close(self):
        if self._handle is not None:
            try:
                win32file.CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *_):
        self.close()

    def iter_blocks(self, cancel_flag=None,
                    pause_flag=None) -> Iterator[tuple[int, bytes]]:
        """Yield (offset, bytes). Maintains queue_depth in-flight reads."""
        if self._handle is None:
            self.open()

        in_flight: list[tuple[int, Any, Any, int]] = []  # (offset, ovl, buf, requested)
        next_offset = self._start

        def _issue(offset: int):
            requested = min(self._block_size, self._end - offset)
            requested = ((requested + SECTOR_SIZE - 1) // SECTOR_SIZE) * SECTOR_SIZE
            buf = win32file.AllocateReadBuffer(requested)
            ovl = pywintypes.OVERLAPPED()
            ovl.Offset = offset & 0xFFFFFFFF
            ovl.OffsetHigh = (offset >> 32) & 0xFFFFFFFF
            ovl.hEvent = win32event.CreateEvent(None, True, False, None)
            try:
                win32file.ReadFile(self._handle, buf, ovl)
            except pywintypes.error as e:
                # ERROR_IO_PENDING (997) is normal for OVERLAPPED reads.
                # Anything else (e.g., ERROR_HANDLE_EOF) we record as zero-bytes.
                if e.winerror not in (997, 0):
                    pass  # GetOverlappedResult will surface the error
            return (offset, ovl, buf, requested)

        # Prime the pipeline
        while len(in_flight) < self._depth and next_offset < self._end:
            in_flight.append(_issue(next_offset))
            next_offset += self._block_size

        try:
            while in_flight:
                if cancel_flag and cancel_flag.is_set():
                    break
                offset, ovl, buf, requested = in_flight.pop(0)
                # Wait for completion
                try:
                    bytes_read = win32file.GetOverlappedResult(self._handle, ovl, True)
                except pywintypes.error:
                    bytes_read = 0
                # Close the event handle to avoid leaking
                try:
                    win32file.CloseHandle(ovl.hEvent)
                except Exception:
                    pass
                if bytes_read > 0:
                    # Slice down to actual bytes — buf may have padding from
                    # sector rounding past the end of the disk.
                    real = min(bytes_read, requested,
                                 max(0, self._end - offset))
                    yield (offset, bytes(buf[:real]))
                # Pause AFTER yielding so consumers process what we have
                if pause_flag is not None:
                    while pause_flag.is_set():
                        if cancel_flag and cancel_flag.is_set():
                            break
                        time.sleep(0.1)
                    if cancel_flag and cancel_flag.is_set():
                        break
                # Issue the next read to keep the pipeline full
                if next_offset < self._end:
                    in_flight.append(_issue(next_offset))
                    next_offset += self._block_size
        finally:
            # Drain — wait for any pending so handles are released cleanly
            for _, ovl, _, _ in in_flight:
                try:
                    win32file.GetOverlappedResult(self._handle, ovl, True)
                except Exception:
                    pass
                try:
                    win32file.CloseHandle(ovl.hEvent)
                except Exception:
                    pass


def make_reader(disk_path: str, start: int, end: int,
                block_size: int, queue_depth: int = 4):
    """Factory: returns an AsyncDiskReader if pywin32 is available, otherwise
    a synchronous fallback. Both expose the same iter_blocks() contract."""
    if _HAS_WIN32:
        try:
            return AsyncDiskReader(disk_path, start, end, block_size, queue_depth)
        except Exception:
            pass
    return _SyncReader(disk_path, start, end, block_size, queue_depth)


def is_async_available() -> bool:
    return _HAS_WIN32
