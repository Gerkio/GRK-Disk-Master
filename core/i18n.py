"""
Lightweight internationalization (i18n).

Gettext-style: the *Spanish* UI string is its own message id, so wrapping a
string with ``t("...")`` is safe even before a translation exists — anything not
yet translated simply stays Spanish instead of showing a raw key. English
translations live in ``core/locales/en.json``.

Usage::

    from core import i18n
    i18n.set_language("en")          # once, at startup, from the saved setting
    label = i18n.t("Discos")          # -> "Disks"
    msg = i18n.t("{n} archivos", n=5) # -> "5 archivos" (or translated)

Switching language at runtime requires rebuilding widgets (they capture their
text on creation), so the UI applies the choice on restart — same as the theme.
"""
from __future__ import annotations

import json
import os

DEFAULT_LANGUAGE = "es"  # source language: message ids are the Spanish strings
AVAILABLE_LANGUAGES = ("es", "en")

_LOCALES_DIR = os.path.join(os.path.dirname(__file__), "locales")
_catalogs: dict[str, dict] = {}
_active = DEFAULT_LANGUAGE


def _load(lang: str) -> dict:
    if lang in _catalogs:
        return _catalogs[lang]
    cat: dict = {}
    try:
        with open(os.path.join(_LOCALES_DIR, f"{lang}.json"), encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            cat = loaded
    except (OSError, json.JSONDecodeError):
        cat = {}
    _catalogs[lang] = cat
    return cat


def available_languages() -> tuple[str, ...]:
    return AVAILABLE_LANGUAGES


def set_language(lang: str) -> str:
    """Set the active language (falls back to the default if unknown).
    Returns the language actually set."""
    global _active
    _active = lang if lang in AVAILABLE_LANGUAGES else DEFAULT_LANGUAGE
    return _active


def get_language() -> str:
    return _active


def t(text: str, /, **kwargs) -> str:
    """Translate a Spanish source string to the active language, then apply any
    ``str.format`` keyword arguments. Untranslated strings stay in Spanish."""
    out = text
    if _active != DEFAULT_LANGUAGE:
        out = _load(_active).get(text, text)
    if kwargs:
        try:
            return out.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return out
    return out
