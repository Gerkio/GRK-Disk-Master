"""Tests for the file-carving engine exposed through forensic_engine.

These cover the pure, deterministic core of the recovery feature: the
signature table, the scan-index builder, container disambiguation
(RIFF / MP4 ftyp), block matching, and footer-based sizing.

forensic_engine imports main (which imports customtkinter); the import is
guarded so the suite degrades to a skip in an environment without the GUI deps
rather than erroring at collection time.
"""
from __future__ import annotations

import struct

import pytest

fe = pytest.importorskip("forensic_engine")

JPEG_SIG = b"\xFF\xD8\xFF\xE0"
JPEG_FOOTER = b"\xFF\xD9"


class TestSignatureTable:
    def test_table_is_populated(self):
        assert isinstance(fe.FILE_SIGNATURES, dict)
        assert len(fe.FILE_SIGNATURES) > 20

    def test_jpeg_signature_present(self):
        info = fe.FILE_SIGNATURES[JPEG_SIG]
        assert info["type"] == "JPEG"
        assert info["ext"] == ".jpg"
        assert info["footer"] == JPEG_FOOTER


class TestBuildScanIndex:
    def test_all_types_includes_container_dispatchers(self):
        direct, containers = fe.build_scan_index()
        assert JPEG_SIG in direct
        patterns = {pat for pat, _delta, _disp in containers}
        assert patterns == {b"RIFF", b"ftyp"}

    def test_filtering_by_type_narrows_direct_and_drops_containers(self):
        direct, containers = fe.build_scan_index(allowed_types=["JPEG"])
        assert all(info["type"] == "JPEG" for info in direct.values())
        # None of WAV/AVI/WEBP/RMID/M4A/MP4… requested -> no container dispatchers.
        assert containers == []


class TestIdentifySpecial:
    def test_riff_wave_is_wav(self):
        header = b"RIFF" + b"\x24\x08\x00\x00" + b"WAVE" + b"\x00" * 20
        info = fe.identify_special(header)
        assert info is not None
        assert info["type"] == "WAV"
        assert info["category"] == "audio"

    def test_riff_avi_is_video(self):
        header = b"RIFF" + b"\x00\x00\x00\x00" + b"AVI " + b"\x00" * 20
        info = fe.identify_special(header)
        assert info is not None
        assert info["type"] == "AVI"
        assert info["category"] == "video"

    def test_ftyp_m4a_is_audio(self):
        header = b"\x00\x00\x00\x20" + b"ftyp" + b"M4A " + b"\x00" * 20
        info = fe.identify_special(header)
        assert info is not None
        assert info["type"] == "M4A"
        assert info["category"] == "audio"

    def test_too_short_returns_none(self):
        assert fe.identify_special(b"RIFF") is None

    def test_unknown_header_returns_none(self):
        assert fe.identify_special(b"XXXXXXXXXXXX") is None


class TestScanBlockForMatches:
    def test_direct_signature_offset(self):
        direct, _ = fe.build_scan_index(allowed_types=["JPEG"])
        block = b"\x00" * 50 + JPEG_SIG + b"\x00" * 50
        matches = fe.scan_block_for_matches(block, 0, direct, [])
        hits = [(off, info["type"]) for off, info in matches]
        assert (50, "JPEG") in hits

    def test_direct_signature_with_base_offset(self):
        direct, _ = fe.build_scan_index(allowed_types=["JPEG"])
        block = b"\x00" * 10 + JPEG_SIG
        matches = fe.scan_block_for_matches(block, 1_000_000, direct, [])
        offsets = [off for off, _ in matches]
        assert 1_000_010 in offsets

    def test_riff_container_match(self):
        direct, containers = fe.build_scan_index()
        block = b"RIFF" + b"\x24\x08\x00\x00" + b"WAVE" + b"\x00" * 32
        matches = fe.scan_block_for_matches(block, 0, direct, containers)
        types_at_zero = [info["type"] for off, info in matches if off == 0]
        assert "WAV" in types_at_zero

    def test_ftyp_container_offset_delta(self):
        direct, containers = fe.build_scan_index()
        # File starts 4 bytes before the 'ftyp' literal (the box-size field).
        block = b"\x00\x00\x00\x20" + b"ftyp" + b"M4A " + b"\x00" * 40
        matches = fe.scan_block_for_matches(block, 0, direct, containers)
        m4a = [(off, info["type"]) for off, info in matches if info["type"] == "M4A"]
        assert (0, "M4A") in m4a

    def test_results_are_sorted_by_offset(self):
        direct, _ = fe.build_scan_index(allowed_types=["JPEG"])
        block = JPEG_SIG + b"\x00" * 100 + JPEG_SIG
        matches = fe.scan_block_for_matches(block, 0, direct, [])
        offsets = [off for off, _ in matches]
        assert offsets == sorted(offsets)


class TestClassifyRecovered:
    def test_footer_based_sizing(self):
        info = fe.FILE_SIGNATURES[JPEG_SIG]
        file_data = JPEG_SIG + b"\x00" * 600 + JPEG_FOOTER + b"\x00" * 10
        size, valid = fe.classify_recovered(file_data, info)
        # size == position of footer end == 4 + 600 + 2
        assert size == 606
        assert valid is True

    def test_no_footer_rejects_validation_required_format(self):
        # A sync-word format that requires validation, fed noise with no
        # determinable size, must be dropped rather than guessed.
        mp3_info = fe.FILE_SIGNATURES[b"\xFF\xFB"]
        assert mp3_info.get("requires_validation") is True
        size, valid = fe.classify_recovered(b"\xFF\xFB" + b"\x00" * 16, mp3_info)
        assert size == 0
        assert valid is False


# ====================================================================
#   Sprint 5 — expanded signatures (3.1)
# ====================================================================
def _tiff_le(ifd_off=8, n_entries=1, tail=120):
    return (b"II*\x00" + struct.pack("<I", ifd_off)
            + struct.pack("<H", n_entries) + b"\x00" * tail)


def _elf64(shoff=200, shnum=3, shentsize=64):
    hdr = bytearray(64)
    hdr[0:4] = b"\x7fELF"
    hdr[4] = 2   # 64-bit
    hdr[5] = 1   # little-endian
    struct.pack_into("<Q", hdr, 0x28, shoff)
    struct.pack_into("<H", hdr, 0x3A, shentsize)
    struct.pack_into("<H", hdr, 0x3C, shnum)
    return bytes(hdr)


def _psd(version=1, channels=3):
    return (b"8BPS" + struct.pack(">H", version) + b"\x00" * 6
            + struct.pack(">H", channels) + b"\x00" * 12)


def _pst():
    return b"!BDN" + b"\x00" * 4 + b"SM" + b"\x00" * 8


class TestExpandedSignatures:
    @pytest.mark.parametrize("sig,typ", [
        (b"II*\x00", "TIFF/RAW"),
        (b"MM\x00*", "TIFF/RAW"),
        (b"8BPS", "PSD"),
        (b"\x7fELF", "ELF"),
        (b"!BDN", "PST/OST"),
    ])
    def test_new_signatures_registered(self, sig, typ):
        assert fe.FILE_SIGNATURES[sig]["type"] == typ

    def test_new_types_in_scan_index(self):
        direct, _ = fe.build_scan_index()
        types = {info["type"] for info in direct.values()}
        assert {"TIFF/RAW", "PSD", "ELF", "PST/OST"} <= types

    @pytest.mark.parametrize("brand,typ,cat", [
        (b"heic", "HEIC", "image"),
        (b"mif1", "HEIC", "image"),
        (b"avif", "AVIF", "image"),
        (b"crx ", "CR3", "image"),
        (b"M4V ", "M4V", "video"),
    ])
    def test_ftyp_modern_brands(self, brand, typ, cat):
        header = b"\x00\x00\x00\x20ftyp" + brand + b"\x00" * 16
        info = fe.identify_special(header)
        assert info is not None
        assert info["type"] == typ
        assert info["category"] == cat


class TestNewValidators:
    def test_tiff_valid(self):
        size, ok = fe.CUSTOM_VALIDATORS["tiff"](_tiff_le())
        assert ok and size > 0

    def test_tiff_rejects_bad_magic_and_offset(self):
        assert fe.CUSTOM_VALIDATORS["tiff"](b"XXXX" + b"\x00" * 20) == (0, False)
        assert fe.CUSTOM_VALIDATORS["tiff"](_tiff_le(ifd_off=4)) == (0, False)
        assert fe.CUSTOM_VALIDATORS["tiff"](_tiff_le(n_entries=0)) == (0, False)
        assert fe.CUSTOM_VALIDATORS["tiff"](_tiff_le(n_entries=9999)) == (0, False)

    def test_elf_computes_size(self):
        # size = e_shoff + e_shnum*e_shentsize = 200 + 3*64
        assert fe.CUSTOM_VALIDATORS["elf"](_elf64()) == (392, True)

    def test_elf_rejects_bad(self):
        assert fe.CUSTOM_VALIDATORS["elf"](b"\x7fELX" + b"\x00" * 80) == (0, False)
        bad = bytearray(_elf64())
        bad[4] = 9  # invalid ei_class
        assert fe.CUSTOM_VALIDATORS["elf"](bytes(bad)) == (0, False)

    def test_psd_valid_and_invalid(self):
        size, ok = fe.CUSTOM_VALIDATORS["psd"](_psd())
        assert ok and size > 0
        assert fe.CUSTOM_VALIDATORS["psd"](_psd(version=9)) == (0, False)
        assert fe.CUSTOM_VALIDATORS["psd"](_psd(channels=99)) == (0, False)

    def test_pst_valid_and_invalid(self):
        size, ok = fe.CUSTOM_VALIDATORS["pst"](_pst())
        assert ok and size > 0
        assert fe.CUSTOM_VALIDATORS["pst"](b"!BDN" + b"\x00" * 10) == (0, False)


class TestExpandedClassifyAndScan:
    def test_classify_tiff_heuristic_size(self):
        info = fe.FILE_SIGNATURES[b"II*\x00"]
        data = _tiff_le(tail=300)
        size, valid = fe.classify_recovered(data, info)
        assert valid is True
        assert size == len(data)

    def test_classify_elf_reports_computed_size(self):
        info = fe.FILE_SIGNATURES[b"\x7fELF"]
        size, valid = fe.classify_recovered(_elf64(), info)
        assert (size, valid) == (392, True)

    def test_scan_finds_elf(self):
        direct, _ = fe.build_scan_index()
        block = b"\xEE" * 100 + _elf64() + b"\xEE" * 100
        matches = fe.scan_block_for_matches(block, 0, direct, [])
        hits = [(off, info["type"]) for off, info in matches]
        assert (100, "ELF") in hits
