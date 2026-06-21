"""
Pure preview-content builders for recovered files.

The UI can render an image preview already; these add the GUI-free primitives
needed to preview the *other* file kinds before recovering them: a classic
hex+ASCII dump, a safe text snippet, and a chooser that picks the right preview
mode for a given file. All pure and unit-tested; rendering is the caller's job.
"""
from __future__ import annotations

_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff",
               ".ico", ".heic", ".avif", ".psd"}
_TEXT_EXTS = {".txt", ".log", ".csv", ".json", ".xml", ".html", ".htm", ".md",
              ".ini", ".cfg", ".rtf", ".srt", ".vtt", ".yaml", ".yml"}
_MEDIA_CATS = {"audio", "video"}


def preview_kind(category=None, ext=None) -> str:
    """Pick a preview mode: ``'image' | 'media' | 'text' | 'hex'``."""
    e = (ext or "").lower()
    if category == "image" or e in _IMAGE_EXTS:
        return "image"
    if category in _MEDIA_CATS:
        return "media"
    if e in _TEXT_EXTS:
        return "text"
    return "hex"


def hexdump(data: bytes, base_offset: int = 0, max_bytes: int = 256,
            width: int = 16) -> str:
    """Classic ``OFFSET  hex bytes  ascii`` dump, capped at ``max_bytes``."""
    view = data[:max_bytes]
    lines = []
    for off in range(0, len(view), width):
        chunk = view[off:off + width]
        hex_part = " ".join(f"{b:02X}" for b in chunk).ljust(width * 3 - 1)
        ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"{base_offset + off:08X}  {hex_part}  {ascii_part}")
    return "\n".join(lines)


def text_preview(data: bytes, max_chars: int = 2000, encoding: str = "utf-8") -> str:
    """Decode a byte snippet to readable text. Decoding errors are replaced and
    control characters (other than newline/tab) are shown as ``.`` so binary
    data fed here can't corrupt the display. Truncated to ``max_chars``."""
    try:
        text = data.decode(encoding, errors="replace")
    except (LookupError, AttributeError):
        text = data.decode("latin1", errors="replace")
    cleaned = "".join(
        c if (c in "\n\t\r" or 32 <= ord(c) < 127 or ord(c) >= 160) else "."
        for c in text
    )
    return cleaned[:max_chars]
