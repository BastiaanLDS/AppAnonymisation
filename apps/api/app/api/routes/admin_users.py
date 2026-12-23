from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_super_admin
from app.core.audit import record_audit
from app.core.security import create_token, hash_refresh_token
from app.core.settings import get_settings
from app.db.session import get_db
from app.models.user import User
from app.models.session import Session as UserSession
from app.schemas.auth import AdminUserUpdateRequest, SessionResponse, TokenResponse, UserResponse

router = APIRouter(prefix="/admin/users", tags=["global user administration"])


@router.get("/pending", response_model=list[UserResponse])
def list_pending_users(
    _admin: Annotated[User, Depends(require_super_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[User]:
    return list(
        db.scalars(
            select(User)
            .where(User.approval_status == "pending")
            .order_by(User.created_at.asc())
        ).all()
    )


@router.post("/{user_id}/approve", response_model=UserResponse)
def approve_user(
    user_id: UUID,
    admin: Annotated[User, Depends(require_super_admin)],
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.global_role == "super_admin":
        raise HTTPException(status_code=409, detail="Super-administrator account cannot be approved here")
    user.approval_status = "approved"
    user.is_active = True
    user.approved_by = admin.id
    user.approved_at = datetime.now(timezone.utc)
    record_audit(db, action="user.registration_approved", actor_id=admin.id, subject_user_id=user.id, request=request)
    db.commit()
    db.refresh(user)
    return user


@router.post("/{user_id}/reject", response_model=UserResponse)
def reject_user(
    user_id: UUID,
    admin: Annotated[User, Depends(require_super_admin)],
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.global_role == "super_admin":
        raise HTTPException(status_code=409, detail="Super-administrator account cannot be rejected")
    user.approval_status = "rejected"
    user.is_active = False
    user.approved_by = admin.id
    user.approved_at = datetime.now(timezone.utc)
    now = datetime.now(timezone.utc)
    db.query(UserSession).filter(
        UserSession.user_id == user.id,
        UserSession.revoked_at.is_(None),
    ).update({UserSession.revoked_at: now}, synchronize_session=False)
    record_audit(db, action="user.registration_rejected", actor_id=admin.id, subject_user_id=user.id, request=request)
    db.commit()
    db.refresh(user)
    return user



@router.get("", response_model=list[UserResponse])
def list_users(
    _admin: Annotated[User, Depends(require_super_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[User]:
    return list(db.scalars(select(User).order_by(User.created_at.desc())).all())


@router.patch("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: UUID,
    payload: AdminUserUpdateRequest,
    admin: Annotated[User, Depends(require_super_admin)],
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == admin.id and payload.is_active is False:
        raise HTTPException(status_code=409, detail="You cannot deactivate your own account")
    if payload.global_role == "super_admin" and user.approval_status != "approved":
        raise HTTPException(status_code=409, detail="Approve the account before granting super-administrator rights")
    if user.id == admin.id and payload.global_role not in (None, "super_admin"):
        raise HTTPException(status_code=409, detail="You cannot remove your own super-administrator role")
    removing_super_admin = (
        user.global_role == "super_admin"
        and (payload.global_role == "user" or payload.is_active is False)
    )
    if removing_super_admin:
        other_super_admins = db.scalar(
            select(User.id).where(
                User.global_role == "super_admin",
                User.id != user.id,
                User.is_active.is_(True),
            ).limit(1)
        )
        if other_super_admins is None:
            raise HTTPException(status_code=409, detail="At least one active super-administrator must remain")
    if payload.global_role is not None:
        user.global_role = payload.global_role
    if payload.is_active is not None:
        user.is_active = payload.is_active
        if not payload.is_active:
            from app.models.session import Session as UserSession
            now = datetime.now(timezone.utc)
            db.query(UserSession).filter(
                UserSession.user_id == user.id,
                UserSession.revoked_at.is_(None),
            ).update({UserSession.revoked_at: now}, synchronize_session=False)
    record_audit(db, action="user.admin_updated", actor_id=admin.id, subject_user_id=user.id, details={"global_role": user.global_role, "is_active": user.is_active}, request=request)
    db.commit()
    db.refresh(user)
    return user



@router.get("/{user_id}/sessions", response_model=list[SessionResponse])
def list_user_sessions(
    user_id: UUID,
    _admin: Annotated[User, Depends(require_super_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[UserSession]:
    if db.get(User, user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")
    return list(
        db.scalars(
            select(UserSession)
            .where(UserSession.user_id == user_id)
            .order_by(UserSession.created_at.desc())
        ).all()
    )


@router.post("/{user_id}/sessions/revoke", status_code=status.HTTP_204_NO_CONTENT)
def revoke_user_sessions(
    user_id: UUID,
    admin: Annotated[User, Depends(require_super_admin)],
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> None:
    if db.get(User, user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user_id == admin.id:
        raise HTTPException(status_code=409, detail="Use logout to end your own current session")
    now = datetime.now(timezone.utc)
    db.query(UserSession).filter(
        UserSession.user_id == user_id,
        UserSession.revoked_at.is_(None),
    ).update({UserSession.revoked_at: now}, synchronize_session=False)
    record_audit(db, action="user.sessions_revoked", actor_id=admin.id, subject_user_id=user_id, request=request)
    db.commit()



@router.post("/{user_id}/impersonate", response_model=TokenResponse)
def start_impersonation(
    user_id: UUID,
    admin: Annotated[User, Depends(require_super_admin)],
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> TokenResponse:
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == admin.id:
        raise HTTPException(status_code=409, detail="You are already using your own account")
    if target.global_role == "super_admin":
        raise HTTPException(status_code=403, detail="Impersonation of another super-administrator is forbidden")
    if not target.is_active or target.approval_status != "approved":
        raise HTTPException(status_code=409, detail="Only active, approved accounts can be impersonated")

    settings = get_settings()
    now = datetime.now(timezone.utc)
    session = UserSession(
        user_id=target.id,
        impersonator_id=admin.id,
        refresh_token_hash="pending",
        expires_at=now + timedelta(seconds=settings.refresh_token_ttl),
        user_agent=request.headers.get("user-agent", "")[:512] or None,
        ip=request.client.host if request.client else None,
    )
    db.add(session)
    db.flush()
    access_token = create_token(
        subject=target.id,
        token_type="access",
        secret=settings.jwt_secret,
        expires_delta=timedelta(seconds=settings.access_token_ttl),
        session_id=session.id,
        actor_id=admin.id,
    )
    refresh_token = create_token(
        subject=target.id,
        token_type="refresh",
        secret=settings.jwt_secret,
        expires_delta=timedelta(seconds=settings.refresh_token_ttl),
        session_id=session.id,
        actor_id=admin.id,
    )
    session.refresh_token_hash = hash_refresh_token(refresh_token)
    record_audit(
        db,
        action="impersonation.started",
        actor_id=admin.id,
        subject_user_id=target.id,
        request=request,
    )
    db.commit()
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.access_token_ttl,
    )
