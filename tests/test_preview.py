"""Tests for core.preview — hex/text preview builders + mode chooser."""
from __future__ import annotations

import pytest

from core.preview import hexdump, preview_kind, text_preview


class TestPreviewKind:
    @pytest.mark.parametrize("category,ext,expected", [
        ("image", None, "image"),
        (None, ".png", "image"),
        (None, ".HEIC", "image"),
        ("audio", None, "media"),
        ("video", None, "media"),
        (None, ".txt", "text"),
        (None, ".json", "text"),
        (None, ".exe", "hex"),
        (None, None, "hex"),
        ("other", ".bin", "hex"),
    ])
    def test_kinds(self, category, ext, expected):
        assert preview_kind(category, ext) == expected


class TestHexdump:
    def test_single_line(self):
        out = hexdump(b"ABC\x00\xff")
        assert out.startswith("00000000  41 42 43 00 FF")
        assert out.endswith("ABC..")
        assert "\n" not in out

    def test_multi_line_offsets(self):
        out = hexdump(bytes(range(20)), width=16)
        lines = out.split("\n")
        assert len(lines) == 2
        assert lines[0].startswith("00000000  ")
        assert lines[1].startswith("00000010  ")

    def test_base_offset(self):
        out = hexdump(b"\x41", base_offset=0x1000)
        assert out.startswith("00001000  41")

    def test_max_bytes_cap(self):
        out = hexdump(bytes(1000), max_bytes=16, width=16)
        assert out.count("\n") == 0  # only one 16-byte line

    def test_empty(self):
        assert hexdump(b"") == ""


class TestTextPreview:
    def test_plain_text(self):
        assert text_preview(b"hello world") == "hello world"

    def test_keeps_newlines_tabs(self):
        assert text_preview(b"a\nb\tc") == "a\nb\tc"

    def test_replaces_control_chars(self):
        assert text_preview(b"a\x00\x01b") == "a..b"

    def test_truncates(self):
        out = text_preview(b"x" * 5000, max_chars=100)
        assert len(out) == 100

    def test_binary_is_safe(self):
        out = text_preview(bytes(range(32)))
        # control bytes (except \t\n\r) become dots; never raises
        assert isinstance(out, str)
