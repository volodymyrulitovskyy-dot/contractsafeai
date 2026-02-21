"""Unit tests for security module."""

import pytest
from app.core.security import (
    hash_password,
    verify_password,
    validate_password_strength,
    create_access_token,
    decode_access_token,
    compute_file_hash,
)


class TestPasswordHashing:
    def test_hash_and_verify(self):
        password = "TestPassword123!"
        hashed = hash_password(password)
        assert hashed != password
        assert verify_password(password, hashed)

    def test_wrong_password(self):
        hashed = hash_password("TestPassword123!")
        assert not verify_password("WrongPassword123!", hashed)


class TestPasswordStrength:
    def test_valid_password(self):
        valid, msg = validate_password_strength("MyStr0ng!Pass99")
        assert valid
        assert msg == ""

    def test_too_short(self):
        valid, msg = validate_password_strength("Short1!")
        assert not valid
        assert "12 characters" in msg

    def test_no_uppercase(self):
        valid, msg = validate_password_strength("nouppercase123!!")
        assert not valid
        assert "uppercase" in msg

    def test_no_lowercase(self):
        valid, msg = validate_password_strength("NOLOWERCASE123!!")
        assert not valid
        assert "lowercase" in msg

    def test_no_digit(self):
        valid, msg = validate_password_strength("NoDigitsHere!!aa")
        assert not valid
        assert "digit" in msg

    def test_no_special(self):
        valid, msg = validate_password_strength("NoSpecialChar123")
        assert not valid
        assert "special" in msg


class TestJWT:
    def test_create_and_decode(self):
        token = create_access_token("user-123", "tenant-456", "admin")
        payload = decode_access_token(token)
        assert payload["sub"] == "user-123"
        assert payload["tenant_id"] == "tenant-456"
        assert payload["role"] == "admin"
        assert "jti" in payload
        assert "exp" in payload

    def test_invalid_token(self):
        with pytest.raises(Exception):
            decode_access_token("invalid-token")


class TestFileHash:
    def test_deterministic(self):
        content = b"test file content"
        hash1 = compute_file_hash(content)
        hash2 = compute_file_hash(content)
        assert hash1 == hash2
        assert len(hash1) == 64  # SHA-256 hex length

    def test_different_content(self):
        hash1 = compute_file_hash(b"content1")
        hash2 = compute_file_hash(b"content2")
        assert hash1 != hash2
