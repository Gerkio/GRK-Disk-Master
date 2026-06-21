"""Tests for core.results — the carving results filter."""
from __future__ import annotations

import pytest

from core.results import filter_results, parse_size_filter

SAMPLE = [
    {"type": "JPEG", "size": 2048, "valid": True, "md5": "aaa", "sector": 10, "offset": 0x100},
    {"type": "PNG", "size": 500, "valid": False, "md5": "bbb", "sector": 20, "offset": 0x200},
    {"type": "JPEG", "size": 5_000_000, "valid": True, "md5": "ccc", "sector": 30, "offset": 0x300},
    {"type": "PDF", "size": 100_000, "valid": True, "md5": "ddd", "sector": 40, "offset": 0xABC},
]


class TestParseSizeFilter:
    def test_units(self):
        assert parse_size_filter("5", "KB") == 5 * 1024
        assert parse_size_filter("2", "MB") == 2 * 1024 ** 2
        assert parse_size_filter("10", "B") == 10

    def test_blank_or_invalid_is_none(self):
        assert parse_size_filter("", "KB") is None
        assert parse_size_filter("abc", "KB") is None
        assert parse_size_filter(None, "KB") is None


class TestFilterResults:
    def test_no_filters_returns_all(self):
        assert filter_results(SAMPLE) == [0, 1, 2, 3]

    def test_type_filter(self):
        assert filter_results(SAMPLE, type_filter="JPEG") == [0, 2]

    def test_type_all_sentinels(self):
        assert filter_results(SAMPLE, type_filter="(todos)") == [0, 1, 2, 3]
        assert filter_results(SAMPLE, type_filter="") == [0, 1, 2, 3]
        assert filter_results(SAMPLE, type_filter=None) == [0, 1, 2, 3]

    def test_valid_only(self):
        assert filter_results(SAMPLE, valid_only=True) == [0, 2, 3]

    def test_size_min(self):
        assert filter_results(SAMPLE, size_min=1000) == [0, 2, 3]

    def test_size_max(self):
        assert filter_results(SAMPLE, size_max=2048) == [0, 1]

    def test_size_range(self):
        # 2048 (idx 0) and 100_000 (idx 3) fall in [1000, 200_000]
        assert filter_results(SAMPLE, size_min=1000, size_max=200_000) == [0, 3]

    def test_search_by_type(self):
        assert filter_results(SAMPLE, search="png") == [1]

    def test_search_by_md5(self):
        assert filter_results(SAMPLE, search="ccc") == [2]

    def test_search_by_hex_offset(self):
        # offset 0xABC -> "abc" in the haystack
        assert filter_results(SAMPLE, search="abc") == [3]

    def test_combined(self):
        assert filter_results(SAMPLE, type_filter="JPEG", valid_only=True,
                              size_min=1_000_000) == [2]

    def test_preserves_order_and_indices(self):
        out = filter_results(SAMPLE, valid_only=True)
        assert all(SAMPLE[i]["valid"] for i in out)
        assert out == sorted(out)

    @pytest.mark.parametrize("bad", [{}, {"type": None}])
    def test_missing_fields_safe(self, bad):
        # must not raise on results missing keys
        filter_results([bad], search="x", size_min=1, size_max=10)
