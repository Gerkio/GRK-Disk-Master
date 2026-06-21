"""
Canonical human-readable formatting helpers.

These consolidate the ~6 near-identical ``_fmt_size`` / ``_fmt_duration``
copies scattered across the UI modules (``app_v2``, ``disks_view``,
``forensics_view``, ``disk_ops``, ``usb_view``). The behaviour here is a
deliberate drop-in match for those copies so call sites can migrate to
``from core.format import fmt_size`` without any visible change.

All functions are defensive: they accept ``None`` / strings / floats and
never raise, returning the em-dash placeholder ``'—'`` when a value cannot
be interpreted.
"""
from __future__ import annotations

PLACEHOLDER = "—"

_KB = 1024
_MB = 1024 ** 2
_GB = 1024 ** 3
_TB = 1024 ** 4


def fmt_size(n) -> str:
    """Format a byte count as a binary-prefixed size, e.g. ``1.50 GB``.

    Mirrors the legacy ``_fmt_size`` exactly: TB/GB use 2 decimals, MB uses 1,
    KB is rounded to a whole number, and sub-KB shows raw bytes. A value that
    cannot be coerced to ``int`` (e.g. ``'abc'``) returns the placeholder; a
    falsy value (``None``, ``''``, ``0``) is treated as ``0`` → ``'0 B'``.
    """
    try:
        n = int(n or 0)
    except (TypeError, ValueError):
        return PLACEHOLDER
    if n >= _TB:
        return f"{n / _TB:.2f} TB"
    if n >= _GB:
        return f"{n / _GB:.2f} GB"
    if n >= _MB:
        return f"{n / _MB:.1f} MB"
    if n >= _KB:
        return f"{n / _KB:.0f} KB"
    return f"{n} B"


def fmt_duration(s) -> str:
    """Format a number of seconds as ``45s`` / ``1m 30s`` / ``1h 1m``.

    Non-positive or non-numeric input returns the placeholder.
    """
    try:
        s = float(s)
    except (TypeError, ValueError):
        return PLACEHOLDER
    if s <= 0:
        return PLACEHOLDER
    if s < 60:
        return f"{int(s)}s"
    if s < 3600:
        return f"{int(s // 60)}m {int(s % 60)}s"
    return f"{int(s // 3600)}h {int((s % 3600) // 60)}m"


def fmt_speed(bytes_per_sec) -> str:
    """Format a transfer rate, e.g. ``45.0 MB/s``. Builds on :func:`fmt_size`.

    Non-positive or non-numeric input returns the placeholder.
    """
    try:
        v = float(bytes_per_sec)
    except (TypeError, ValueError):
        return PLACEHOLDER
    if v <= 0:
        return PLACEHOLDER
    return f"{fmt_size(int(v))}/s"


def fmt_eta(remaining_bytes, bytes_per_sec) -> str:
    """Estimate time-to-completion from bytes left and current throughput.

    Returns the placeholder when throughput is zero/unknown or inputs are
    non-numeric.
    """
    try:
        remaining = float(remaining_bytes)
        rate = float(bytes_per_sec)
    except (TypeError, ValueError):
        return PLACEHOLDER
    if rate <= 0 or remaining <= 0:
        return PLACEHOLDER
    return fmt_duration(remaining / rate)


def format_progress(done_bytes, total_bytes=None, *,
                    speed_bps=None, eta_s=None, files=None) -> str:
    """Build a rich one-line progress string for the activity dock, e.g.::

        1.20 GB / 2.00 TB · 45.0 MB/s · ETA 30m · 1234 archivos

    Every field is optional; only the ones provided (and meaningful) appear.
    Never raises — bad inputs are simply dropped.
    """
    parts: list[str] = []

    done = fmt_size(done_bytes)
    if total_bytes:
        total = fmt_size(total_bytes)
        if total != PLACEHOLDER and done != PLACEHOLDER:
            parts.append(f"{done} / {total}")
        elif done != PLACEHOLDER:
            parts.append(done)
    elif done != PLACEHOLDER:
        parts.append(done)

    if speed_bps:
        spd = fmt_speed(speed_bps)
        if spd != PLACEHOLDER:
            parts.append(spd)

    if eta_s:
        eta = fmt_duration(eta_s)
        if eta != PLACEHOLDER:
            parts.append(f"ETA {eta}")

    if files is not None:
        try:
            n = int(files)
            parts.append(f"{n} archivo" + ("" if n == 1 else "s"))
        except (TypeError, ValueError):
            pass

    return " · ".join(parts)


def fmt_percent(done, total, decimals: int = 0) -> str:
    """Format ``done/total`` as a percentage string, e.g. ``42%``.

    Returns the placeholder when ``total`` is zero/unknown or inputs are
    non-numeric. The result is clamped to the ``0–100`` range.
    """
    try:
        done = float(done)
        total = float(total)
    except (TypeError, ValueError):
        return PLACEHOLDER
    if total <= 0:
        return PLACEHOLDER
    pct = max(0.0, min(100.0, done / total * 100.0))
    return f"{pct:.{decimals}f}%"
