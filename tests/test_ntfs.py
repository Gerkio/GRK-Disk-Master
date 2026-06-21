"""Tests for core.ntfs — the MFT FILE-record parser.

A minimal but structurally-valid 1024-byte record is synthesized so the parser
can be exercised without a real NTFS volume.
"""
from __future__ import annotations

import struct

from core import ntfs

CREATED_FT = 130_000_000_000_000_000
MODIFIED_FT = 132_000_000_000_000_000


def _attr_resident(atype, content, attr_id=0):
    content_off = 24
    body = bytearray(content_off + len(content))
    struct.pack_into("<I", body, 0, atype)
    body[8] = 0          # resident
    body[9] = 0          # name length (unnamed)
    struct.pack_into("<H", body, 14, attr_id)
    struct.pack_into("<I", body, 16, len(content))
    struct.pack_into("<H", body, 20, content_off)
    body[content_off:content_off + len(content)] = content
    body += b"\x00" * ((-len(body)) % 8)
    struct.pack_into("<I", body, 4, len(body))   # total attribute length
    return bytes(body)


def _std_info(created_ft, modified_ft):
    c = bytearray(48)
    struct.pack_into("<Q", c, 0, created_ft)
    struct.pack_into("<Q", c, 8, modified_ft)
    return bytes(c)


def _file_name(name, namespace, parent=5, real_size=0):
    nm = name.encode("utf-16-le")
    c = bytearray(66 + len(nm))
    struct.pack_into("<Q", c, 0, parent)
    struct.pack_into("<Q", c, 48, real_size)
    c[64] = len(name)
    c[65] = namespace
    c[66:66 + len(nm)] = nm
    return bytes(c)


def _build_record(name="foto.jpg", data=b"hello"):
    rec = bytearray(1024)
    rec[0:4] = b"FILE"
    struct.pack_into("<H", rec, 4, 48)     # USA offset
    struct.pack_into("<H", rec, 6, 3)      # USA count (1 USN + 2 fixups)
    struct.pack_into("<H", rec, 16, 1)     # sequence
    struct.pack_into("<H", rec, 18, 1)     # hard link count
    struct.pack_into("<H", rec, 20, 56)    # first attribute offset
    struct.pack_into("<H", rec, 22, 0x01)  # flags: in use
    struct.pack_into("<I", rec, 28, 1024)  # allocated size

    attrs = (
        _attr_resident(ntfs.ATTR_STANDARD_INFORMATION, _std_info(CREATED_FT, MODIFIED_FT))
        + _attr_resident(ntfs.ATTR_FILE_NAME, _file_name("FOTO~1.JPG", ntfs.NS_DOS, real_size=len(data)))
        + _attr_resident(ntfs.ATTR_FILE_NAME, _file_name(name, ntfs.NS_WIN32, real_size=len(data)))
        + _attr_resident(ntfs.ATTR_DATA, data)
    )
    off = 56
    rec[off:off + len(attrs)] = attrs
    off += len(attrs)
    struct.pack_into("<I", rec, off, 0xFFFFFFFF)  # end marker
    struct.pack_into("<I", rec, 24, off + 4)      # used size

    # Fixup: protected sector-end bytes hold the USN; originals live in the USA.
    usn = b"\x01\x02"
    rec[48:50] = usn
    rec[50:52] = b"\xAA\xAA"
    rec[52:54] = b"\xBB\xBB"
    rec[510:512] = usn
    rec[1022:1024] = usn
    return bytes(rec)


class TestFiletime:
    def test_epoch(self):
        # FILETIME for 1970-01-01 -> unix 0
        assert ntfs.filetime_to_unix(116_444_736_000_000_000) == 0.0

    def test_zero_is_none(self):
        assert ntfs.filetime_to_unix(0) is None

    def test_positive(self):
        assert ntfs.filetime_to_unix(MODIFIED_FT) > 0


class TestFixup:
    def test_restores_sector_ends(self):
        fixed = ntfs.apply_fixup(_build_record())
        assert fixed[510:512] == b"\xAA\xAA"
        assert fixed[1022:1024] == b"\xBB\xBB"

    def test_mismatch_returns_unchanged(self):
        rec = bytearray(_build_record())
        rec[510:512] = b"\x99\x99"  # break the USN guard
        out = ntfs.apply_fixup(bytes(rec))
        assert out[510:512] == b"\x99\x99"  # left as-is


class TestParseDataRuns:
    def test_single_run(self):
        assert ntfs.parse_data_runs(bytes([0x21, 0x18, 0x00, 0x01, 0x00])) == [(24, 256)]

    def test_two_runs_negative_delta(self):
        data = bytes([0x21, 0x10, 0x00, 0x01, 0x11, 0x05, 0xF0, 0x00])
        assert ntfs.parse_data_runs(data) == [(16, 256), (5, 240)]

    def test_empty(self):
        assert ntfs.parse_data_runs(b"") == []
        assert ntfs.parse_data_runs(b"\x00") == []


class TestParseMftRecord:
    def test_rejects_non_file_record(self):
        assert ntfs.parse_mft_record(b"BAAD" + b"\x00" * 1020) is None
        assert ntfs.parse_mft_record(b"\x00" * 10) is None

    def test_basic_metadata(self):
        info = ntfs.parse_mft_record(_build_record())
        assert info is not None
        assert info["in_use"] is True
        assert info["is_dir"] is False
        assert info["parent_ref"] == 5

    def test_prefers_long_name_over_dos_alias(self):
        info = ntfs.parse_mft_record(_build_record(name="foto.jpg"))
        assert info["name"] == "foto.jpg"  # not FOTO~1.JPG

    def test_resident_data_size(self):
        info = ntfs.parse_mft_record(_build_record(data=b"hello world!"))
        assert info["size"] == len("hello world!")
        assert info["data_resident"] is True

    def test_timestamps(self):
        info = ntfs.parse_mft_record(_build_record())
        assert info["modified"] == ntfs.filetime_to_unix(MODIFIED_FT)
        assert info["created"] == ntfs.filetime_to_unix(CREATED_FT)

    def test_unicode_name(self):
        info = ntfs.parse_mft_record(_build_record(name="ñoño_2024.jpg"))
        assert info["name"] == "ñoño_2024.jpg"
