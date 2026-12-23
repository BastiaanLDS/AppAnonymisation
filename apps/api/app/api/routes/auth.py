from datetime import datetime, timedelta, timezone
import hmac
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.security import (\n    hash_password,
    DUMMY_PASSWORD_HASH,
    create_token,
    decode_token,
    hash_refresh_token,
    verify_password,
)
from app.core.settings import get_settings
from app.db.session import get_db
from app.models.session import Session as UserSession
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest, RefreshRequest, TokenResponse, UserResponse

router = APIRouter(prefix="/auth", tags=["authentication"])\n\n\n@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)\ndef register(payload: RegisterRequest, db: Annotated[Session, Depends(get_db)]) -> User:\n    existing = db.scalar(select(User).where(User.email == payload.email))\n    if existing is not None:\n        raise HTTPException(status_code=409, detail="An account with this email already exists")\n    user = User(\n        email=payload.email,\n        full_name=payload.full_name.strip(),\n        password_hash=hash_password(payload.password),\n        is_active=False,\n        global_role="user",\n        approval_status="pending",\n    )\n    db.add(user)\n    db.commit()\n    db.refresh(user)\n    return user


def _issue_tokens(user: User, db: Session, session: UserSession | None = None) -> TokenResponse:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    if session is None:
        session = UserSession(
            user_id=user.id,
            refresh_token_hash="pending",
            expires_at=now + timedelta(seconds=settings.refresh_token_ttl),
        )
        db.add(session)
        db.flush()

    access = create_token(
        subject=user.id, token_type="access", secret=settings.jwt_secret,
        expires_delta=timedelta(seconds=settings.access_token_ttl),
    )
    refresh_token = create_token(
        subject=user.id, token_type="refresh", secret=settings.jwt_secret,
        expires_delta=timedelta(seconds=settings.refresh_token_ttl),
        session_id=session.id,
    )
    session.refresh_token_hash = hash_refresh_token(refresh_token)
    session.expires_at = now + timedelta(seconds=settings.refresh_token_ttl)
    db.commit()
    return TokenResponse(
        access_token=access,
        refresh_token=refresh_token,
        expires_in=settings.access_token_ttl,
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request,
          db: Annotated[Session, Depends(get_db)]) -> TokenResponse:
    user = db.scalar(select(User).where(User.email == payload.email))
    password_ok = verify_password(
        payload.password, user.password_hash if user else DUMMY_PASSWORD_HASH
    )
    if user is None or not password_ok or not user.is_active or user.approval_status != "approved":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user.last_login_at = datetime.now(timezone.utc)
    return _issue_tokens(user, db)


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest,
            db: Annotated[Session, Depends(get_db)]) -> TokenResponse:
    settings = get_settings()
    try:
        claims = decode_token(payload.refresh_token, settings.jwt_secret, "refresh")
        user_id, session_id = UUID(claims["sub"]), UUID(claims["sid"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        raise HTTPException(status_code=401, detail="Invalid refresh token") from None

    session = db.scalar(
        select(UserSession)
        .where(UserSession.id == session_id)
        .with_for_update()
    )
    now = datetime.now(timezone.utc)
    digest = hash_refresh_token(payload.refresh_token)
    if (session is None or session.user_id != user_id or session.revoked_at is not None
            or session.expires_at <= now
            or not hmac.compare_digest(session.refresh_token_hash, digest)):
        raise HTTPException(status_code=401, detail="Refresh session is invalid")

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="User is inactive")
    return _issue_tokens(user, db, session)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(payload: RefreshRequest,
           db: Annotated[Session, Depends(get_db)]) -> None:
    settings = get_settings()
    try:
        claims = decode_token(payload.refresh_token, settings.jwt_secret, "refresh")
        session_id = UUID(claims["sid"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        return
    session = db.get(UserSession, session_id)
    if session and hmac.compare_digest(
        session.refresh_token_hash, hash_refresh_token(payload.refresh_token)
    ):
        session.revoked_at = datetime.now(timezone.utc)
        db.commit()


@router.get("/me", response_model=UserResponse)
def me(user: Annotated[User, Depends(get_current_user)]) -> UserResponse:
    return user
