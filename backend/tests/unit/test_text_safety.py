"""Unit tests for database text sanitization helpers."""

from app.core.text_safety import sanitize_text_for_storage


def test_sanitize_text_for_storage_strips_nul_bytes():
    value = "hello\x00world\x00!"
    assert sanitize_text_for_storage(value) == "helloworld!"


def test_sanitize_text_for_storage_none_passthrough():
    assert sanitize_text_for_storage(None) is None

