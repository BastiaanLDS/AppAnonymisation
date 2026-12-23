from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_token
from app.core.settings import get_settings
from app.db.session import get_db
from app.models.user import User
from app.models.session import Session as UserSession
from datetime import datetime, timezone

bearer_scheme = HTTPBearer()


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    try:
        claims = decode_token(credentials.credentials, get_settings().jwt_secret, "access")
        user_id = UUID(claims["sub"])
        session_id = UUID(claims["sid"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    session = db.get(UserSession, session_id)
    now = datetime.now(timezone.utc)
    actor_claim = claims.get("act")
    expected_actor = str(session.impersonator_id) if session and session.impersonator_id else None
    if (session is None or session.user_id != user_id or session.revoked_at is not None
            or session.expires_at <= now or actor_claim != expected_actor):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has expired or been revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.get(User, user_id)
    if session.impersonator_id is not None:
        admin = db.get(User, session.impersonator_id)
        if admin is None or not admin.is_active or admin.global_role != "super_admin":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="The administrator session authorizing impersonation is no longer active",
            )
    if user is None or not user.is_active or user.approval_status != "approved":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Inactive or unknown user",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_super_admin(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    if user.global_role != "super_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super-administrator privileges required",
        )
    return user
