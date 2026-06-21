"""Tests for the ThemeManager live-switching infrastructure in theme.py.

Only the pure subscribe/notify + palette-swap logic is exercised (root=None),
so no Tk window is created.
"""
from __future__ import annotations

import pytest

theme = pytest.importorskip("theme")


@pytest.fixture(autouse=True)
def _restore_theme():
    saved_subs = list(theme._subscribers)
    saved_name = theme.ACTIVE_THEME
    theme._subscribers.clear()
    yield
    theme._subscribers.clear()
    theme._subscribers.extend(saved_subs)
    theme.apply_theme(saved_name)


def test_apply_theme_live_swaps_palette_in_place():
    colors_obj = theme.COLORS
    theme.apply_theme_live("light")
    assert theme.ACTIVE_THEME == "light"
    # Same dict object, mutated in place (module-level imports stay valid).
    assert theme.COLORS is colors_obj
    assert theme.COLORS["primary"] == theme.PALETTES["light"]["primary"]


def test_subscribe_is_notified():
    calls = []
    theme.subscribe(lambda: calls.append(1))
    n = theme.apply_theme_live("high_contrast")
    assert calls == [1]
    assert n == 1


def test_unsubscribe_stops_notifications():
    calls = []
    unsub = theme.subscribe(lambda: calls.append(1))
    theme.apply_theme_live("light")
    unsub()
    theme.apply_theme_live("dark")
    assert calls == [1]


def test_duplicate_subscribe_registers_once():
    calls = []
    cb = lambda: calls.append(1)  # noqa: E731
    theme.subscribe(cb)
    theme.subscribe(cb)
    theme.apply_theme_live("light")
    assert calls == [1]


def test_subscriber_exception_does_not_break_others():
    calls = []

    def boom():
        raise RuntimeError("subscriber blew up")

    theme.subscribe(boom)
    theme.subscribe(lambda: calls.append(1))
    # must not raise, and the healthy subscriber still runs
    theme.apply_theme_live("light")
    assert calls == [1]


def test_invalid_name_falls_back_to_dark():
    theme.apply_theme_live("nonexistent")
    assert theme.ACTIVE_THEME == "dark"
