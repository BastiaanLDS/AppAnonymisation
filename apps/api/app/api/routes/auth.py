from datetime import datetime, timedelta, timezone
import hmac
import secrets
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.audit import record_audit
from app.core.security import (
    hash_password,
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
from app.models.project import Project
from app.models.project_member import ProjectMember
from app.services.object_storage import upload_avatar, download_avatar, delete_avatar
from app.services.avatar_image import normalize_avatar
from app.schemas.auth import (
    LoginRequest, RegisterRequest, RefreshRequest, TokenResponse, UserResponse,
    ProfileUpdateRequest, PasswordChangeRequest,
)

router = APIRouter(prefix="/auth", tags=["authentication"])

def _impersonator_from_request(request: Request) -> UUID | None:
    authorization = request.headers.get("authorization", "")
    if not authorization.lower().startswith("bearer "):
        return None
    try:
        claims = decode_token(
            authorization[7:].strip(), get_settings().jwt_secret, "access"
        )
        return UUID(claims["act"]) if claims.get("act") else None
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        return None



@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Annotated[Session, Depends(get_db)]) -> User:
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    user = User(
        email=payload.email,
        first_name=payload.first_name.strip(),
        last_name=payload.last_name.strip(),
        full_name=f"{payload.first_name.strip()} {payload.last_name.strip()}",
        password_hash=hash_password(payload.password),
        is_active=False,
        global_role="user",
        approval_status="pending",
    )
    db.add(user)
    db.flush()
    record_audit(db, action="user.registration_requested", subject_user_id=user.id, request=request)
    db.commit()
    db.refresh(user)
    return user


def _issue_tokens(user: User, db: Session, session: UserSession | None = None, request: Request | None = None) -> TokenResponse:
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
        session_id=session.id,
        actor_id=session.impersonator_id,
    )
    refresh_token = create_token(
        subject=user.id, token_type="refresh", secret=settings.jwt_secret,
        expires_delta=timedelta(seconds=settings.refresh_token_ttl),
        session_id=session.id,
        actor_id=session.impersonator_id,
    )
    if request is not None:
        session.user_agent = request.headers.get("user-agent", "")[:512] or None
        session.ip = request.client.host if request.client else None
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
    record_audit(db, action="auth.login", actor_id=user.id, subject_user_id=user.id, request=request)
    return _issue_tokens(user, db, request=request)


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, request: Request,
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
    return _issue_tokens(user, db, session, request)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(payload: RefreshRequest, request: Request,
           db: Annotated[Session, Depends(get_db)]) -> None:
    settings = get_settings()
    try:
        claims = decode_token(payload.refresh_token, settings.jwt_secret, "refresh")
        session_id = UUID(claims["sid"])
        subject_id = UUID(claims["sub"])
        actor_id = UUID(claims.get("act", claims["sub"]))
        was_impersonating = "act" in claims
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        return
    session = db.get(UserSession, session_id)
    if session and hmac.compare_digest(
        session.refresh_token_hash, hash_refresh_token(payload.refresh_token)
    ):
        session.revoked_at = datetime.now(timezone.utc)
        record_audit(db, action="auth.logout", actor_id=actor_id, subject_user_id=subject_id, request=request)
        if was_impersonating:
            record_audit(db, action="impersonation.ended", actor_id=actor_id, subject_user_id=subject_id, request=request)
        db.commit()


@router.get("/me", response_model=UserResponse)
def me(user: Annotated[User, Depends(get_current_user)]) -> UserResponse:
    return user



@router.patch("/me", response_model=UserResponse)
def update_my_profile(
    payload: ProfileUpdateRequest,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    user.first_name = payload.first_name.strip()
    user.last_name = payload.last_name.strip()
    user.full_name = f"{payload.first_name.strip()} {payload.last_name.strip()}"
    record_audit(db, action="user.profile_updated", actor_id=user.id, subject_user_id=user.id, request=request)
    db.commit()
    db.refresh(user)
    return user


@router.put("/me/avatar", response_model=UserResponse)
async def upload_my_avatar(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
) -> User:
    content = await file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="La photo ne doit pas dépasser 5 Mo")
    try:
        normalized, content_type, extension = normalize_avatar(content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    storage_key = f"users/{user.id}/avatar.{extension}"
    try:
        upload_avatar(storage_key, normalized, content_type)
    except Exception:
        raise HTTPException(status_code=503, detail="Le stockage des photos est temporairement indisponible") from None

    previous_key = user.avatar_storage_key
    user.avatar_storage_key = storage_key
    user.avatar_content_type = content_type
    record_audit(db, action="user.avatar_updated", actor_id=user.id, subject_user_id=user.id, request=request)
    db.commit()
    db.refresh(user)
    if previous_key and previous_key != storage_key:
        try:
            delete_avatar(previous_key)
        except Exception:
            pass
    return user


@router.get("/me/avatar")
def get_my_avatar(
    user: Annotated[User, Depends(get_current_user)],
) -> Response:
    if not user.avatar_storage_key or not user.avatar_content_type:
        raise HTTPException(status_code=404, detail="Aucune photo de profil")
    try:
        content = download_avatar(user.avatar_storage_key)
    except Exception:
        raise HTTPException(status_code=404, detail="Photo de profil introuvable") from None
    return Response(
        content=content,
        media_type=user.avatar_content_type,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.delete("/me/avatar", response_model=UserResponse)
def delete_my_avatar(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    previous_key = user.avatar_storage_key
    user.avatar_storage_key = None
    user.avatar_content_type = None
    record_audit(db, action="user.avatar_deleted", actor_id=user.id, subject_user_id=user.id, request=request)
    db.commit()
    db.refresh(user)
    if previous_key:
        try:
            delete_avatar(previous_key)
        except Exception:
            pass
    return user


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_my_password(
    payload: PasswordChangeRequest,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    if _impersonator_from_request(request) is not None:
        raise HTTPException(status_code=403, detail="Password changes are disabled during account impersonation")
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    if payload.new_password != payload.confirm_new_password:
        raise HTTPException(status_code=400, detail="New password confirmation does not match")
    if payload.current_password == payload.new_password:
        raise HTTPException(status_code=400, detail="New password must be different")
    user.password_hash = hash_password(payload.new_password)
    record_audit(db, action="user.password_changed", actor_id=user.id, subject_user_id=user.id, request=request)
    now = datetime.now(timezone.utc)
    db.query(UserSession).filter(
        UserSession.user_id == user.id,
        UserSession.revoked_at.is_(None),
    ).update({UserSession.revoked_at: now}, synchronize_session=False)
    db.commit()



@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_account(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    if _impersonator_from_request(request) is not None:
        raise HTTPException(status_code=403, detail="Return to your administrator account before deleting this account")
    owned_project = db.scalar(
        select(Project.id).where(Project.created_by == user.id).limit(1)
    )
    owned_membership = db.scalar(
        select(ProjectMember.id).where(
            ProjectMember.user_id == user.id,
            ProjectMember.role == "owner",
        ).limit(1)
    )
    if user.global_role == "super_admin":
        other_super_admin = db.scalar(
            select(User.id).where(
                User.global_role == "super_admin",
                User.is_active.is_(True),
                User.id != user.id,
            ).limit(1)
        )
        if other_super_admin is None:
            raise HTTPException(
                status_code=409,
                detail="Transfer super-administrator responsibility before deleting this account",
            )
    if owned_project is not None or owned_membership is not None:
        raise HTTPException(
            status_code=409,
            detail="Transfer or delete every project you own before deleting your account",
        )

    avatar_key = user.avatar_storage_key
    record_audit(
        db,
        action="user.account_deleted",
        actor_id=user.id,
        subject_user_id=user.id,
        request=request,
    )
    user.email = f"deleted-{user.id}@accounts.appanonym.invalid"
    user.first_name = "Compte"
    user.last_name = "supprimé"
    user.full_name = "Compte supprimé"
    user.avatar_storage_key = None
    user.avatar_content_type = None
    user.password_hash = hash_password(secrets.token_urlsafe(48))
    user.is_active = False
    user.global_role = "user"
    user.approval_status = "rejected"
    now = datetime.now(timezone.utc)
    db.query(UserSession).filter(
        UserSession.user_id == user.id,
        UserSession.revoked_at.is_(None),
    ).update({UserSession.revoked_at: now}, synchronize_session=False)
    db.commit()
    if avatar_key:
        try:
            delete_avatar(avatar_key)
        except Exception:
            pass


@router.post("/impersonation/end", status_code=status.HTTP_204_NO_CONTENT)
def end_impersonation(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> None:
    authorization = request.headers.get("authorization", "")
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Impersonation session required")
    settings = get_settings()
    try:
        claims = decode_token(authorization[7:].strip(), settings.jwt_secret, "access")
        target_id = UUID(claims["sub"])
        session_id = UUID(claims["sid"])
        admin_id = UUID(claims["act"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        raise HTTPException(status_code=401, detail="Invalid impersonation token") from None

    session = db.get(UserSession, session_id)
    admin = db.get(User, admin_id)
    if (
        session is None
        or session.user_id != target_id
        or session.impersonator_id != admin_id
        or session.revoked_at is not None
        or admin is None
        or admin.global_role != "super_admin"
    ):
        raise HTTPException(status_code=403, detail="Impersonation session is no longer valid")

    session.revoked_at = datetime.now(timezone.utc)
    record_audit(
        db,
        action="impersonation.ended",
        actor_id=admin_id,
        subject_user_id=target_id,
        request=request,
    )
    db.commit()
