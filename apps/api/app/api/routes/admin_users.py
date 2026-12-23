from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_super_admin
from app.core.audit import record_audit
from app.db.session import get_db
from app.models.user import User
from app.models.session import Session as UserSession
from app.schemas.auth import AdminUserUpdateRequest, SessionResponse, UserResponse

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
