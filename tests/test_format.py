"""Tests for core.format — the canonical human-readable formatters."""
from __future__ import annotations

import pytest

from core.format import (
    PLACEHOLDER,
    fmt_duration,
    fmt_eta,
    fmt_percent,
    fmt_size,
    fmt_speed,
    format_progress,
)


class TestFmtSize:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (0, "0 B"),
            (1, "1 B"),
            (512, "512 B"),
            (1023, "1023 B"),
            (1024, "1 KB"),
            (2048, "2 KB"),
            (1024 ** 2, "1.0 MB"),
            (5 * 1024 ** 2, "5.0 MB"),
            (1024 ** 3, "1.00 GB"),
            (3 * 1024 ** 3 // 2, "1.50 GB"),
            (1024 ** 4, "1.00 TB"),
            (2 * 1024 ** 4, "2.00 TB"),
        ],
    )
    def test_known_sizes(self, value, expected):
        assert fmt_size(value) == expected

    def test_falsy_is_zero(self):
        # `None or 0` -> 0, matching the legacy helpers' behaviour.
        assert fmt_size(None) == "0 B"
        assert fmt_size("") == "0 B"

    def test_non_numeric_returns_placeholder(self):
        assert fmt_size("abc") == PLACEHOLDER
        assert fmt_size([1, 2]) == PLACEHOLDER

    def test_numeric_string_is_parsed(self):
        assert fmt_size("2048") == "2 KB"


class TestFmtDuration:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (5, "5s"),
            (59, "59s"),
            (60, "1m 0s"),
            (90, "1m 30s"),
            (3599, "59m 59s"),
            (3600, "1h 0m"),
            (3661, "1h 1m"),
            (7325, "2h 2m"),
        ],
    )
    def test_known_durations(self, value, expected):
        assert fmt_duration(value) == expected

    @pytest.mark.parametrize("value", [0, -1, -100])
    def test_non_positive_returns_placeholder(self, value):
        assert fmt_duration(value) == PLACEHOLDER

    def test_non_numeric_returns_placeholder(self):
        assert fmt_duration(None) == PLACEHOLDER
        assert fmt_duration("nope") == PLACEHOLDER


class TestFmtSpeed:
    def test_rate(self):
        assert fmt_speed(1024 ** 2) == "1.0 MB/s"
        assert fmt_speed(45 * 1024 ** 2) == "45.0 MB/s"

    @pytest.mark.parametrize("value", [0, -5, None, "x"])
    def test_invalid_returns_placeholder(self, value):
        assert fmt_speed(value) == PLACEHOLDER


class TestFmtEta:
    def test_basic(self):
        # 100 MB remaining at 10 MB/s -> 10 seconds
        assert fmt_eta(100 * 1024 ** 2, 10 * 1024 ** 2) == "10s"

    def test_zero_rate_is_placeholder(self):
        assert fmt_eta(1024, 0) == PLACEHOLDER

    def test_nothing_remaining_is_placeholder(self):
        assert fmt_eta(0, 1024) == PLACEHOLDER

    def test_non_numeric_is_placeholder(self):
        assert fmt_eta("a", "b") == PLACEHOLDER


class TestFormatProgress:
    def test_full_line(self):
        out = format_progress(
            3 * 1024 ** 3 // 2, 2 * 1024 ** 4,
            speed_bps=45 * 1024 ** 2, eta_s=1800, files=1234,
        )
        assert "1.50 GB / 2.00 TB" in out
        assert "45.0 MB/s" in out
        assert "ETA 30m" in out
        assert "1234 archivos" in out
        assert " · " in out

    def test_only_done(self):
        assert format_progress(1024) == "1 KB"

    def test_no_total_keeps_done(self):
        out = format_progress(5 * 1024 ** 2, None, speed_bps=1024 ** 2)
        assert out == "5.0 MB · 1.0 MB/s"

    def test_singular_file(self):
        assert "1 archivo" in format_progress(1024, files=1)
        assert "archivos" not in format_progress(1024, files=1)

    def test_plural_and_zero_files(self):
        assert "2 archivos" in format_progress(1024, files=2)
        assert "0 archivos" in format_progress(1024, files=0)

    def test_zero_speed_and_eta_dropped(self):
        out = format_progress(1024, 2048, speed_bps=0, eta_s=0)
        assert "/s" not in out
        assert "ETA" not in out
        assert out == "1 KB / 2 KB"

    def test_zero_done(self):
        assert format_progress(0) == "0 B"


class TestFmtPercent:
    def test_basic(self):
        assert fmt_percent(1, 2) == "50%"
        assert fmt_percent(1, 3, decimals=1) == "33.3%"

    def test_clamped(self):
        assert fmt_percent(150, 100) == "100%"
        assert fmt_percent(-10, 100) == "0%"

    def test_zero_total_is_placeholder(self):
        assert fmt_percent(5, 0) == PLACEHOLDER

    def test_non_numeric_is_placeholder(self):
        assert fmt_percent("a", "b") == PLACEHOLDER
