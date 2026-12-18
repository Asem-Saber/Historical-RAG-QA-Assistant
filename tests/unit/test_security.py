import time

import jwt
import pytest

from src.core.config import JWT_ALGORITHM, MIN_PASSWORD_LENGTH
from src.core.security import (
    AuthError,
    WeakPassword,
    create_access_token,
    decode_access_token,
    hash_password,
    new_family,
    require_secret,
    validate_password,
    verify_password,
)

TEST_SECRET = "unit-test-secret-" + "x" * 32
OTHER_SECRET = "a-different-secret-" + "y" * 32


@pytest.fixture
def secret(monkeypatch):
    # Without this the tests read JWT_SECRET from .env, which passes locally
    # and fails on a clean checkout. Two of them also passed for the wrong
    # reason in CI: decode raised for the missing secret, not the bad token.
    monkeypatch.setattr("src.core.security.JWT_SECRET", TEST_SECRET)


def test_hash_is_salted_and_verifies():
    first = hash_password("correct horse battery")
    second = hash_password("correct horse battery")

    assert first != second
    assert verify_password("correct horse battery", first)
    assert verify_password("correct horse battery", second)


def test_wrong_password_fails():
    assert not verify_password("wrong", hash_password("correct horse battery"))


def test_verify_against_garbage_returns_false_rather_than_raising():
    assert verify_password("anything", "not-a-bcrypt-hash") is False
    assert verify_password("anything", "") is False


def test_short_passwords_are_rejected():
    with pytest.raises(WeakPassword):
        validate_password("a" * (MIN_PASSWORD_LENGTH - 1))


def test_passwords_over_the_bcrypt_limit_are_rejected():
    # bcrypt truncates at 72 bytes; two distinct long passwords would otherwise
    # hash to the same value and be interchangeable.
    with pytest.raises(WeakPassword):
        validate_password("a" * 73)


def test_multibyte_passwords_count_bytes_not_characters():
    with pytest.raises(WeakPassword):
        validate_password("é" * 40)  # 80 bytes


def test_token_round_trip(secret):
    token = create_access_token("user-123", "fam-1")
    claims = decode_access_token(token)
    assert claims.user_id == "user-123"
    assert claims.family == "fam-1"
    assert claims.issued_at > 0


def test_expired_token_is_rejected(secret):
    token = create_access_token("user-123", "fam-1", expires_minutes=-1)
    with pytest.raises(AuthError):
        decode_access_token(token)


def test_token_without_a_family_is_rejected(secret):
    forged = jwt.encode(
        {"sub": "user-123", "typ": "access", "iat": int(time.time()), "exp": int(time.time()) + 600},
        TEST_SECRET,
        algorithm=JWT_ALGORITHM,
    )
    with pytest.raises(AuthError):
        decode_access_token(forged)


def test_a_refresh_shaped_token_cannot_be_used_as_access(secret):
    forged = jwt.encode(
        {
            "sub": "user-123",
            "fam": "fam-1",
            "typ": "refresh",
            "iat": int(time.time()),
            "exp": int(time.time()) + 600,
        },
        TEST_SECRET,
        algorithm=JWT_ALGORITHM,
    )
    with pytest.raises(AuthError):
        decode_access_token(forged)


def test_families_are_unique():
    assert new_family() != new_family()
    assert len(new_family()) == 32


def test_token_signed_with_another_secret_is_rejected(secret):
    forged = jwt.encode(
        {"sub": "user-123", "exp": int(time.time()) + 600},
        OTHER_SECRET,
        algorithm=JWT_ALGORITHM,
    )
    with pytest.raises(AuthError):
        decode_access_token(forged)


def test_unsigned_token_is_rejected(secret):
    forged = jwt.encode(
        {"sub": "user-123", "exp": int(time.time()) + 600}, "", algorithm="none"
    )
    with pytest.raises(AuthError):
        decode_access_token(forged)


def test_token_without_a_subject_is_rejected(secret):
    token = jwt.encode(
        {"exp": int(time.time()) + 600}, TEST_SECRET, algorithm=JWT_ALGORITHM
    )
    with pytest.raises(AuthError):
        decode_access_token(token)


def test_token_without_an_expiry_is_rejected(secret):
    token = jwt.encode({"sub": "user-123"}, TEST_SECRET, algorithm=JWT_ALGORITHM)
    with pytest.raises(AuthError):
        decode_access_token(token)


def test_missing_secret_raises(monkeypatch):
    monkeypatch.setattr("src.core.security.JWT_SECRET", "")
    with pytest.raises(AuthError, match="JWT_SECRET"):
        require_secret()
