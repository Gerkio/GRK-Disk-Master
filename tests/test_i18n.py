"""Tests for core.i18n — gettext-style (Spanish source = message id)."""
from __future__ import annotations

import pytest

from core import i18n


@pytest.fixture(autouse=True)
def _restore_language():
    saved = i18n.get_language()
    yield
    i18n.set_language(saved)


def test_default_is_spanish():
    i18n.set_language("es")
    assert i18n.get_language() == "es"
    # In the source language the msgid is returned verbatim.
    assert i18n.t("Discos") == "Discos"


def test_english_translation():
    i18n.set_language("en")
    assert i18n.t("Discos") == "Disks"
    assert i18n.t("Forense") == "Forensics"


def test_untranslated_falls_back_to_source():
    i18n.set_language("en")
    assert i18n.t("Una cadena sin traducir") == "Una cadena sin traducir"


def test_format_kwargs():
    i18n.set_language("es")
    assert i18n.t("{n} archivos", n=5) == "5 archivos"
    i18n.set_language("en")
    assert i18n.t("{n} archivos", n=5) == "5 files"


def test_format_with_missing_kwarg_is_safe():
    i18n.set_language("es")
    # Missing placeholder must not raise; returns the unformatted string.
    assert i18n.t("{n} archivos") == "{n} archivos"


def test_invalid_language_falls_back_to_default():
    assert i18n.set_language("zz") == "es"
    assert i18n.get_language() == "es"


def test_available_languages():
    assert i18n.available_languages() == ("es", "en")
