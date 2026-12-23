from datetime import timedelta
from uuid import uuid4

import jwt
import pytest

from app.core.security import (
    create_token, decode_token, hash_password, hash_refresh_token, verify_password,
)


def test_password_hash_verifies_without_storing_plaintext() -> None:
    password = "Correct-Horse-Battery-Staple-2026!"
    encoded = hash_password(password)
    assert encoded != password
    assert verify_password(password, encoded)
    assert not verify_password("wrong-password", encoded)


def test_refresh_tokens_are_stored_as_one_way_hashes() -> None:
    token = "opaque-refresh-token-value"
    assert hash_refresh_token(token) != token
    assert hash_refresh_token(token) == hash_refresh_token(token)


def test_access_token_has_expected_type_and_subject() -> None:
    user_id = uuid4()
    token = create_token(
        subject=user_id, token_type="access", secret="x" * 48,
        expires_delta=timedelta(minutes=5),
    )
    claims = decode_token(token, "x" * 48, "access")
    assert claims["sub"] == str(user_id)
    with pytest.raises(jwt.InvalidTokenError):
        decode_token(token, "x" * 48, "refresh")


def test_expired_token_is_rejected() -> None:
    token = create_token(
        subject=uuid4(), token_type="access", secret="x" * 48,
        expires_delta=timedelta(seconds=-1),
    )
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_token(token, "x" * 48, "access")



def test_access_token_can_preserve_impersonating_administrator_identity() -> None:
    target_id = uuid4()
    admin_id = uuid4()
    session_id = uuid4()
    token = create_token(
        subject=target_id,
        token_type="access",
        secret="x" * 48,
        expires_delta=timedelta(minutes=5),
        session_id=session_id,
        actor_id=admin_id,
    )
    claims = decode_token(token, "x" * 48, "access")
    assert claims["sub"] == str(target_id)
    assert claims["sid"] == str(session_id)
    assert claims["act"] == str(admin_id)
