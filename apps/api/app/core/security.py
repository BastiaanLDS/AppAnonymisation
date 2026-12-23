"""Password hashing and signed token helpers."""
from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from uuid import UUID

import jwt
from pwdlib import PasswordHash

_password_hash = PasswordHash.recommended()
DUMMY_PASSWORD_HASH = _password_hash.hash(secrets.token_urlsafe(32))


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return _password_hash.verify(password, password_hash)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_token(
    *,
    subject: UUID,
    token_type: str,
    secret: str,
    expires_delta: timedelta,
    session_id: UUID | None = None,
    actor_id: UUID | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    claims = {
        "sub": str(subject),
        "type": token_type,
        "iat": now,
        "exp": now + expires_delta,
        "jti": secrets.token_urlsafe(24),
    }
    if session_id is not None:
        claims["sid"] = str(session_id)
    if actor_id is not None:
        claims["act"] = str(actor_id)
    return jwt.encode(claims, secret, algorithm="HS256")


def decode_token(token: str, secret: str, expected_type: str) -> dict:
    claims = jwt.decode(token, secret, algorithms=["HS256"])
    if claims.get("type") != expected_type:
        raise jwt.InvalidTokenError("Unexpected token type")
    return claims
