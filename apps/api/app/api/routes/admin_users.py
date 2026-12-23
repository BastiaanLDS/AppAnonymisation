from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_super_admin
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import UserResponse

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
    db.commit()
    db.refresh(user)
    return user


@router.post("/{user_id}/reject", response_model=UserResponse)
def reject_user(
    user_id: UUID,
    admin: Annotated[User, Depends(require_super_admin)],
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
    db.commit()
    db.refresh(user)
    return user
