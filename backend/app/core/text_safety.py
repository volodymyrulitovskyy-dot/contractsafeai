"""Helpers for sanitizing text before database persistence."""

from __future__ import annotations


def sanitize_text_for_storage(value: str | None) -> str | None:
    """
    PostgreSQL `text` columns reject the NUL character (0x00).
    Remove NUL bytes and normalize invalid unicode sequences.
    """
    if value is None:
        return None

    text = str(value).replace("\x00", "")
    try:
        text = text.encode("utf-8", errors="replace").decode("utf-8")
    except Exception:
        # Keep a best-effort sanitized value instead of failing caller paths.
        text = text.replace("\x00", "")
    return text

