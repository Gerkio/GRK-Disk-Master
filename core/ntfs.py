"""
NTFS Master File Table (MFT) record parser — foundation for filesystem-based
recovery.

Carving recovers file *contents* but loses names, folders and timestamps.
Parsing the MFT recovers files *with* their original name, size and dates, and
(for non-resident files) the cluster run-list needed to read their data.

This module is the pure, GUI-free, unit-tested core: given the raw bytes of a
single 1024-byte MFT record it returns the file's metadata. Walking the whole
$MFT off a live disk (and reading the runs) is the integration layer built on
top — it needs admin + a real volume, so it is kept separate.

References: NTFS FILE record + attribute layout (Microsoft/​forensics specs).
"""
from __future__ import annotations

import struct

FILE_SIGNATURE = b"FILE"
_END = 0xFFFFFFFF

# Attribute type codes
ATTR_STANDARD_INFORMATION = 0x10
ATTR_FILE_NAME = 0x30
ATTR_DATA = 0x80

# $FILE_NAME namespaces
NS_POSIX = 0
NS_WIN32 = 1
NS_DOS = 2
NS_WIN32_DOS = 3

# Preference when a file has several $FILE_NAME attributes: keep the real
# long name, never the 8.3 DOS alias. Higher rank wins.
_NS_RANK = {NS_WIN32_DOS: 3, NS_WIN32: 2, NS_POSIX: 1, NS_DOS: 0}

# 100-ns ticks between 1601-01-01 (FILETIME epoch) and 1970-01-01 (Unix epoch)
_FILETIME_EPOCH_DELTA = 11_644_473_600


def filetime_to_unix(ft: int):
    """Convert a Windows FILETIME (100-ns ticks since 1601) to a Unix timestamp
    (float seconds). Returns ``None`` for a zero/empty value."""
    if not ft:
        return None
    return ft / 10_000_000 - _FILETIME_EPOCH_DELTA


def apply_fixup(record: bytes, sector_size: int = 512) -> bytes:
    """Apply the NTFS Update Sequence Array (fixup). The last 2 bytes of each
    sector are replaced by the array's stored originals. Returns a corrected
    copy; on any inconsistency returns the record unchanged (best-effort)."""
    if len(record) < 8:
        return record
    usa_off, usa_count = struct.unpack_from("<HH", record, 4)
    if usa_count < 1 or usa_off + usa_count * 2 > len(record):
        return record
    usn = record[usa_off:usa_off + 2]
    out = bytearray(record)
    for i in range(1, usa_count):
        sector_end = i * sector_size - 2
        if sector_end + 2 > len(record):
            break
        # The protected 2 bytes must currently equal the USN.
        if record[sector_end:sector_end + 2] != usn:
            return record  # mismatch -> don't risk corrupting; return as-is
        out[sector_end:sector_end + 2] = record[usa_off + i * 2:usa_off + i * 2 + 2]
    return bytes(out)


def parse_data_runs(data: bytes):
    """Decode a non-resident attribute's data-run list into a list of
    ``(length_clusters, lcn)`` tuples. ``lcn`` is the absolute logical cluster
    number, or ``None`` for a sparse run."""
    runs: list[tuple[int, int | None]] = []
    i = 0
    lcn = 0
    n = len(data)
    while i < n:
        header = data[i]
        i += 1
        if header == 0:
            break
        len_bytes = header & 0x0F
        off_bytes = (header >> 4) & 0x0F
        if len_bytes == 0 or i + len_bytes + off_bytes > n:
            break
        run_len = int.from_bytes(data[i:i + len_bytes], "little")
        i += len_bytes
        if off_bytes:
            delta = int.from_bytes(data[i:i + off_bytes], "little", signed=True)
            i += off_bytes
            lcn += delta
            runs.append((run_len, lcn))
        else:
            runs.append((run_len, None))  # sparse
    return runs


def _decode_name(content: bytes):
    """Extract (name, namespace) from a $FILE_NAME attribute content blob."""
    if len(content) < 66:
        return None, None
    name_len = content[64]
    namespace = content[65]
    raw = content[66:66 + name_len * 2]
    try:
        return raw.decode("utf-16-le", errors="replace"), namespace
    except Exception:
        return None, namespace


def parse_mft_record(record: bytes, sector_size: int = 512):
    """Parse one MFT FILE record into a metadata dict, or ``None`` if it is not a
    valid in-use FILE record.

    Returned keys: ``name``, ``is_dir``, ``in_use``, ``size``,
    ``data_resident``, ``parent_ref``, ``modified`` (unix ts or None),
    ``created`` (unix ts or None), ``data_runs`` (list, empty if resident).
    """
    if len(record) < 48 or record[:4] != FILE_SIGNATURE:
        return None

    record = apply_fixup(record, sector_size)

    flags = struct.unpack_from("<H", record, 22)[0]
    first_attr = struct.unpack_from("<H", record, 20)[0]
    info: dict[str, object] = {
        "name": None,
        "is_dir": bool(flags & 0x02),
        "in_use": bool(flags & 0x01),
        "size": 0,
        "data_resident": True,
        "parent_ref": None,
        "modified": None,
        "created": None,
        "data_runs": [],
    }

    best_rank = -1  # prefer Win32/Win32+DOS names over the 8.3 DOS alias
    off = first_attr
    n = len(record)
    # Bounded loop: each attribute advances by its length; guard against 0/overrun.
    for _ in range(64):
        if off + 8 > n:
            break
        atype, alen = struct.unpack_from("<II", record, off)
        if atype == _END or alen == 0 or off + alen > n:
            break
        non_resident = record[off + 8]

        if not non_resident and off + 24 <= n:
            content_len, content_off = struct.unpack_from("<IH", record, off + 16)
            cstart = off + content_off
            content = record[cstart:cstart + content_len]

            if atype == ATTR_STANDARD_INFORMATION and len(content) >= 32:
                created, modified = struct.unpack_from("<QQ", content, 0)
                info["created"] = filetime_to_unix(created)
                info["modified"] = filetime_to_unix(modified)

            elif atype == ATTR_FILE_NAME and len(content) >= 66:
                info["parent_ref"] = struct.unpack_from("<Q", content, 0)[0] & 0xFFFFFFFFFFFF
                fn_real_size = struct.unpack_from("<Q", content, 48)[0]
                name, ns = _decode_name(content)
                if name is not None and ns is not None:
                    rank = _NS_RANK.get(ns, 0)
                    if rank > best_rank:
                        best_rank = rank
                        info["name"] = name
                if info["size"] == 0 and fn_real_size:
                    info["size"] = fn_real_size  # fallback until $DATA seen

            elif atype == ATTR_DATA and record[off + 9] == 0:  # unnamed default stream
                info["size"] = content_len
                info["data_resident"] = True

        elif non_resident and atype == ATTR_DATA and record[off + 9] == 0:
            if off + 56 <= n:
                real_size = struct.unpack_from("<Q", record, off + 48)[0]
                run_off = struct.unpack_from("<H", record, off + 32)[0]
                info["size"] = real_size
                info["data_resident"] = False
                info["data_runs"] = parse_data_runs(record[off + run_off:off + alen])

        off += alen

    return info
