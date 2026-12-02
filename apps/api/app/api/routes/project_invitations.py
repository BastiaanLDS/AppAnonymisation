import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.project_permissions import require_project_role
from app.db.session import get_db
from app.models.project_invitation import ProjectInvitation
from app.models.project_member import ProjectMember
from app.models.user import User
from app.schemas.invitations import (
    ProjectInvitationCreate, ProjectInvitationCreated, ProjectInvitationResponse,
)

router = APIRouter(prefix="/projects/{project_id}/invitations", tags=["project invitations"])
INVITATION_TTL = timedelta(days=7)


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@router.post("", response_model=ProjectInvitationCreated, status_code=status.HTTP_201_CREATED)
def create_project_invitation(
    project_id: UUID,
    payload: ProjectInvitationCreate,
    actor: Annotated[ProjectMember, Depends(require_project_role("admin"))],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectInvitation:
    if payload.role == "admin" and actor.role != "owner":
        raise HTTPException(status_code=403, detail="Only the owner can grant admin")

    email = str(payload.email).strip().lower()
    member = db.scalar(
        select(ProjectMember)
        .join(ProjectMember.user)
        .where(
            ProjectMember.project_id == project_id,
            User.email == email,
        )
    )
    if member is not None:
        raise HTTPException(status_code=409, detail="User is already a project member")

    now = datetime.now(timezone.utc)
    pending = db.scalar(
        select(ProjectInvitation).where(
            ProjectInvitation.project_id == project_id,
            ProjectInvitation.email == email,
            ProjectInvitation.accepted_at.is_(None),
            ProjectInvitation.revoked_at.is_(None),
            ProjectInvitation.expires_at > now,
        )
    )
    if pending is not None:
        raise HTTPException(status_code=409, detail="A pending invitation already exists")

    # Retire stale invitations before creating a replacement.
    stale = db.scalars(
        select(ProjectInvitation).where(
            ProjectInvitation.project_id == project_id,
            ProjectInvitation.email == email,
            ProjectInvitation.accepted_at.is_(None),
            ProjectInvitation.revoked_at.is_(None),
        )
    ).all()
    for invitation in stale:
        invitation.revoked_at = now

    token = secrets.token_urlsafe(32)
    invitation = ProjectInvitation(
        project_id=project_id,
        email=email,
        role=payload.role,
        token_hash=_token_digest(token),
        invited_by=actor.user_id,
        expires_at=now + INVITATION_TTL,
    )
    db.add(invitation)
    db.commit()
    db.refresh(invitation)
    # The raw token is returned once; only its SHA-256 digest is persisted.
    invitation.token = token
    return invitation


@router.get("", response_model=list[ProjectInvitationResponse])
def list_project_invitations(
    project_id: UUID,
    actor: Annotated[ProjectMember, Depends(require_project_role("admin"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[ProjectInvitation]:
    return list(db.scalars(
        select(ProjectInvitation)
        .where(ProjectInvitation.project_id == project_id)
        .order_by(ProjectInvitation.created_at.desc())
    ).all())


@router.delete("/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_project_invitation(
    project_id: UUID,
    invitation_id: UUID,
    actor: Annotated[ProjectMember, Depends(require_project_role("admin"))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    invitation = db.scalar(
        select(ProjectInvitation).where(
            ProjectInvitation.id == invitation_id,
            ProjectInvitation.project_id == project_id,
        )
    )
    if invitation is None:
        raise HTTPException(status_code=404, detail="Invitation not found")
    if invitation.accepted_at is not None:
        raise HTTPException(status_code=409, detail="Accepted invitations cannot be revoked")
    if invitation.revoked_at is not None:
        raise HTTPException(status_code=409, detail="Invitation is already revoked")
    invitation.revoked_at = datetime.now(timezone.utc)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
