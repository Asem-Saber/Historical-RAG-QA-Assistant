import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from src.core.config import (
    ACCESS_TOKEN_MINUTES,
    JWT_ALGORITHM,
    JWT_SECRET,
    MAX_PASSWORD_BYTES,
    MIN_PASSWORD_LENGTH,
)


class AuthError(Exception):
    pass


@dataclass(frozen=True)
class Claims:
    user_id: str
    family: str
    issued_at: int


class WeakPassword(AuthError):
    pass


def require_secret() -> str:
    if not JWT_SECRET:
        raise AuthError("JWT_SECRET is not set")
    return JWT_SECRET


def validate_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise WeakPassword(f"password must be at least {MIN_PASSWORD_LENGTH} characters")
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise WeakPassword(f"password must be at most {MAX_PASSWORD_BYTES} bytes")


def hash_password(password: str) -> str:
    validate_password(password)
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def new_family() -> str:
    return secrets.token_hex(16)


def create_access_token(
    subject: str,
    family: str,
    expires_minutes: int = ACCESS_TOKEN_MINUTES,
) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": subject,
        "fam": family,
        "typ": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expires_minutes)).timestamp()),
    }
    return jwt.encode(payload, require_secret(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> Claims:
    try:
        payload = jwt.decode(
            token,
            require_secret(),
            algorithms=[JWT_ALGORITHM],
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise AuthError(str(exc)) from exc

    if payload.get("typ") != "access":
        raise AuthError("token is not an access token")

    subject = payload.get("sub")
    family = payload.get("fam")
    if not subject:
        raise AuthError("token has no subject")
    if not family:
        raise AuthError("token has no family")

    return Claims(str(subject), str(family), int(payload["iat"]))
