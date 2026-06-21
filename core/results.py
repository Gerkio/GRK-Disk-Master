"""
Pure filtering helpers for the carving results table.

The forensics view already offers search / type / size / valid-only filters; this
extracts the matching predicate into one tested, GUI-free function so the logic
is covered and reusable. Behaviour mirrors the original view exactly.
"""
from __future__ import annotations

_UNITS = {"B": 1, "KB": 1024, "MB": 1024 ** 2, "GB": 1024 ** 3}


def parse_size_filter(text, unit: str = "B"):
    """Parse a size-filter field (e.g. ``"5"`` + ``"MB"``) into bytes.
    Returns ``None`` for blank/invalid input (meaning "no bound")."""
    try:
        return float(text) * _UNITS.get(unit, 1)
    except (TypeError, ValueError):
        return None


def filter_results(found, *, search: str = "", type_filter=None,
                   valid_only: bool = False, size_min=None, size_max=None):
    """Return the indices of ``found`` (list of result dicts) that match the
    given filters, preserving order.

    A result dict has keys like ``type``, ``size``, ``valid``, ``md5``,
    ``sector``, ``offset``. ``type_filter`` of ``None``/``''``/``'(todos)'``
    means "any type". ``search`` matches case-insensitively against the
    type / md5 / sector / hex-offset of each result.
    """
    needle = (search or "").lower().strip()
    if type_filter in ("", "(todos)", None):
        type_filter = None

    out: list[int] = []
    for i, f in enumerate(found):
        if type_filter is not None and f.get("type") != type_filter:
            continue
        if valid_only and not f.get("valid"):
            continue
        size = f.get("size", 0) or 0
        if size_min is not None and size < size_min:
            continue
        if size_max is not None and size > size_max:
            continue
        if needle:
            hay = (f"{f.get('type', '')} {f.get('md5', '')} "
                   f"{f.get('sector', '')} {f.get('offset', 0):x}").lower()
            if needle not in hay:
                continue
        out.append(i)
    return out
