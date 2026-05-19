"""
Forensic engine — convenience wrappers over the methods defined on
DiskManagerApp in main.py.

Why a wrapper rather than a re-export?
The carving/validation logic was implemented as @staticmethod / @classmethod
plus a couple of regular instance methods on DiskManagerApp. The legacy UI
still depends on those methods being on the class. Rather than duplicate
~700 lines of well-tested engine code (single source of truth) or refactor
both call sites at once, we expose a thin proxy here that lets the new
shell call the engine using ordinary functions, while leaving main.py
untouched. Phase 6 polish can collapse this into a proper module.
"""
from __future__ import annotations

from main import DiskManagerApp as _E


# Public re-exports (class attributes / true static methods)
FILE_SIGNATURES         = _E.FILE_SIGNATURES
CUSTOM_VALIDATORS       = _E._CUSTOM_VALIDATORS
identify_special        = _E._identify_special          # static
smart_audio_size        = _E._smart_audio_size          # static
validate_audio          = _E._validate_audio            # static
mp3_frame_walk          = _E._mp3_frame_walk            # static
adts_walk               = _E._adts_walk                 # static
flac_walk               = _E._flac_walk                 # static
ogg_walk                = _E._ogg_walk                  # static
mp4_walk                = _E._mp4_walk                  # static
scan_block_for_matches  = _E._scan_block_for_matches    # static


def build_scan_index(allowed_types=None):
    """classmethod wrapper."""
    return _E._build_scan_index(allowed_types)


# `_classify_recovered` and `_run_parallel_scan` were defined as instance methods
# but only access class-level attributes through `self`. Wrap them with a tiny
# proxy that exposes the same surface so they can run without a real
# DiskManagerApp instance (which we can't create — only one ctk.CTk root allowed).
class _Proxy:
    FILE_SIGNATURES         = _E.FILE_SIGNATURES
    _CUSTOM_VALIDATORS      = _E._CUSTOM_VALIDATORS
    _identify_special       = staticmethod(_E._identify_special)
    _smart_audio_size       = staticmethod(_E._smart_audio_size)
    _validate_audio         = staticmethod(_E._validate_audio)
    _scan_block_for_matches = staticmethod(_E._scan_block_for_matches)

    # classmethod from main; rebound here
    @classmethod
    def _build_scan_index(cls, allowed_types=None):
        return _E._build_scan_index(allowed_types)

    # These two are imported as plain function objects so Python's descriptor
    # protocol binds `self=_proxy_instance` when accessed via an instance.
    _classify_recovered = _E._classify_recovered
    _run_parallel_scan  = _E._run_parallel_scan


_proxy = _Proxy()


def classify_recovered(file_data, info):
    return _proxy._classify_recovered(file_data, info)


def run_parallel_scan(disk_index, max_bytes, allowed_types,
                      n_workers, block_mb, on_match, on_progress, cancel_flag):
    """Legacy entry point (sync I/O, no LBA range, no pause). Kept for the
    classic UI. New code should call run_parallel_scan_v2()."""
    return _proxy._run_parallel_scan(disk_index, max_bytes, allowed_types,
                                      n_workers, block_mb, on_match, on_progress,
                                      cancel_flag)


# ====================================================================
#   Phase 7: async-I/O scan engine with LBA range + pause/resume
# ====================================================================
# Separate function so the legacy code path is untouched.
import threading as _threading
import queue as _queue
import hashlib as _hashlib
import time as _time


def run_parallel_scan_v2(disk_index, start_byte, end_byte, allowed_types,
                          n_workers, block_mb, on_match, on_progress,
                          cancel_flag, pause_flag=None):
    """Async-I/O parallel carving scan over a byte range.

    Improvements over v1:
      * Reader uses Win32 OVERLAPPED I/O (`async_reader.AsyncDiskReader`)
        with a queue depth of `n_workers`, keeping the disk pipeline
        saturated on SSDs / NVMe.
      * Scans an explicit `[start_byte, end_byte)` range instead of
        always starting at 0 — enables LBA-range mode and resume.
      * Honours an optional `pause_flag` (threading.Event). When set, the
        reader and scanners pause between blocks; clear it to resume.
      * Skip-past + zero-extra-IO when a file fits inside the current
        block (huge win for small audio / image files which are the
        common case in carving).

    Returns (reader_thread, scanner_threads). Caller joins or relies on
    cancel_flag to stop early.
    """
    direct_sigs, container_patterns = _E._build_scan_index(allowed_types)
    block_size = max(1, block_mb) * 1024 * 1024
    overlap = 64
    disk_path = f"\\\\.\\PhysicalDrive{disk_index}"
    sizing_cap = 8 * 1024 * 1024  # initial sizing read cap; grow on demand

    block_q: _queue.Queue = _queue.Queue(maxsize=max(2, n_workers * 4))
    bytes_lock = _threading.Lock()
    bytes_read = [int(start_byte)]
    files_found = [0]

    # Track the previous block's last `overlap` bytes so signatures crossing
    # a block boundary are still detected. Single-producer so a plain ref OK.
    prev_tail_holder = {'data': b'', 'next_offset': int(start_byte)}
    prev_tail_lock = _threading.Lock()

    def reader():
        try:
            from async_reader import make_reader
            reader_obj = make_reader(disk_path, int(start_byte), int(end_byte),
                                       block_size=block_size,
                                       queue_depth=max(2, n_workers))
            try:
                reader_obj.open()
                for offset, data in reader_obj.iter_blocks(cancel_flag, pause_flag):
                    block_q.put((offset, data))
            finally:
                reader_obj.close()
        except Exception:
            pass
        finally:
            for _ in range(n_workers):
                try: block_q.put(None)
                except Exception: pass

    def scanner():
        # Each scanner has its own sync handle for "deep reads" past the
        # current block (only triggered when a file straddles the boundary).
        try:
            scan_disk = open(disk_path, 'rb')
        except Exception:
            return

        try:
            while True:
                if cancel_flag and cancel_flag.is_set():
                    break
                try:
                    item = block_q.get(timeout=0.5)
                except _queue.Empty:
                    continue
                if item is None:
                    break
                base, block = item
                # Pause check — workers also block here when paused
                if pause_flag is not None:
                    while pause_flag.is_set():
                        if cancel_flag and cancel_flag.is_set():
                            break
                        _time.sleep(0.1)
                    if cancel_flag and cancel_flag.is_set():
                        break

                # Build the scan window with the previous block's tail glued
                # in front so cross-boundary signatures are caught.
                with prev_tail_lock:
                    if base == prev_tail_holder['next_offset']:
                        tail = prev_tail_holder['data']
                    else:
                        tail = b''  # out of order — skip the boundary opt
                    prev_tail_holder['data'] = block[-overlap:] if len(block) >= overlap else block
                    prev_tail_holder['next_offset'] = base + len(block)

                scan_data = (tail + block) if tail else block
                scan_base = base - len(tail)
                block_end = base + len(block)

                matches = _E._scan_block_for_matches(
                    scan_data, scan_base, direct_sigs, container_patterns)

                next_safe_offset = 0
                for abs_off, info in matches:
                    if cancel_flag and cancel_flag.is_set():
                        break
                    if abs_off < next_safe_offset:
                        continue
                    max_size = info.get('max_size', 10 * 1024 * 1024)

                    # ── KEY OPTIMIZATION ──
                    # If the entire candidate file fits in our current
                    # in-memory window, slice from there instead of issuing
                    # a fresh `seek + read` against the drive. Cuts redundant
                    # I/O dramatically for the small-file common case.
                    # Otherwise read just `sizing_cap` bytes for the walker
                    # to find the file end (instead of the full max_size).
                    file_data: bytes
                    rel_off = abs_off - scan_base
                    available_in_block = len(scan_data) - rel_off
                    desired = min(max_size, sizing_cap)
                    if available_in_block >= desired:
                        file_data = scan_data[rel_off: rel_off + desired]
                    else:
                        # Take what's in the block + extend with one read
                        try:
                            scan_disk.seek(abs_off + available_in_block)
                            extra = scan_disk.read(desired - available_in_block)
                        except OSError:
                            continue
                        file_data = scan_data[rel_off:] + extra

                    actual_size, is_valid = _proxy._classify_recovered(file_data, info)
                    if actual_size <= 0:
                        continue

                    # If walker says size > what we read, fetch the rest for
                    # accurate MD5 (and for the Recovered file). Cap at max_size.
                    if actual_size > len(file_data):
                        try:
                            scan_disk.seek(abs_off + len(file_data))
                            more = scan_disk.read(min(actual_size, max_size) - len(file_data))
                            file_data = file_data + more
                        except OSError:
                            pass

                    md5_hash = _hashlib.md5(file_data[:actual_size]).hexdigest()
                    next_safe_offset = abs_off + actual_size
                    with bytes_lock:
                        files_found[0] += 1
                    on_match({
                        'sector': abs_off // 512,
                        'offset': abs_off,
                        'type':   info['type'],
                        'ext':    info['ext'],
                        'size':   actual_size,
                        'valid':  is_valid,
                        'md5':    md5_hash,
                        'category': info.get('category', 'other'),
                    })

                with bytes_lock:
                    bytes_read[0] = max(bytes_read[0], block_end)
                    on_progress(bytes_read[0], files_found[0])
        except Exception:
            pass
        finally:
            try: scan_disk.close()
            except Exception: pass

    reader_thread = _threading.Thread(target=reader, daemon=True,
                                         name='grk-reader-async')
    scanner_threads = [_threading.Thread(target=scanner, daemon=True,
                                              name=f'grk-scan-v2-{i}')
                          for i in range(n_workers)]
    reader_thread.start()
    for t in scanner_threads:
        t.start()
    return reader_thread, scanner_threads
