from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.project_permissions import require_project_role
from app.db.session import get_db
from app.domain.enums import ProjectStatus
from app.models.anonymization_profile import AnonymizationProfile
from app.models.project import Project
from app.models.project_member import ProjectMember
from app.models.user import User
from app.schemas.projects import (
    ProjectCreate,
    ProjectMemberCreate,
    ProjectMemberResponse,
    ProjectMemberRoleUpdate,
    ProjectResponse,
    ProjectUpdate,
)

router = APIRouter(prefix="/projects", tags=["projects"])


def _visible_project(db: Session, project_id: UUID) -> Project:
    project = db.scalar(
        select(Project).where(Project.id == project_id, Project.deleted_at.is_(None))
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _member_response(member: ProjectMember) -> ProjectMemberResponse:
    return ProjectMemberResponse(
        id=member.id,
        user_id=member.user_id,
        email=member.user.email,
        full_name=member.user.full_name,
        role=member.role,
        created_at=member.created_at,
    )


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Project:
    profile = db.get(AnonymizationProfile, payload.profile_id)
    if profile is None:
        raise HTTPException(status_code=422, detail="Unknown anonymization profile")

    project = Project(
        name=payload.name.strip(),
        description=payload.description,
        profile_id=payload.profile_id,
        created_by=user.id,
    )
    if not project.name:
        raise HTTPException(status_code=422, detail="Project name cannot be blank")
    db.add(project)
    db.flush()
    db.add(ProjectMember(
        project_id=project.id,
        user_id=user.id,
        role="owner",
        invited_by=user.id,
    ))
    db.commit()
    db.refresh(project)
    return project


@router.get("", response_model=list[ProjectResponse])
def list_projects(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[Project]:
    return list(db.scalars(
        select(Project)
        .join(ProjectMember, ProjectMember.project_id == Project.id)
        .where(
            ProjectMember.user_id == user.id,
            Project.deleted_at.is_(None),
        )
        .order_by(Project.updated_at.desc())
    ).all())


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("viewer"))],
    db: Annotated[Session, Depends(get_db)],
) -> Project:
    return _visible_project(db, project_id)


@router.patch("/{project_id}", response_model=ProjectResponse)
def update_project(
    project_id: UUID,
    payload: ProjectUpdate,
    membership: Annotated[ProjectMember, Depends(require_project_role("editor"))],
    db: Annotated[Session, Depends(get_db)],
) -> Project:
    project = _visible_project(db, project_id)
    changes = payload.model_dump(exclude_unset=True)
    if "name" in changes:
        changes["name"] = changes["name"].strip() if changes["name"] else ""
        if not changes["name"]:
            raise HTTPException(status_code=422, detail="Project name cannot be blank")
    if "profile_id" in changes and changes["profile_id"] is not None:
        if db.get(AnonymizationProfile, changes["profile_id"]) is None:
            raise HTTPException(status_code=422, detail="Unknown anonymization profile")
    for key, value in changes.items():
        setattr(project, key, value)
    db.commit()
    db.refresh(project)
    return project


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_project(
    project_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("owner"))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    project = _visible_project(db, project_id)
    project.status = ProjectStatus.ARCHIVED
    from datetime import datetime, timezone
    project.deleted_at = datetime.now(timezone.utc)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{project_id}/members", response_model=list[ProjectMemberResponse])
def list_project_members(
    project_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("viewer"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[ProjectMemberResponse]:
    members = db.scalars(
        select(ProjectMember)
        .where(ProjectMember.project_id == project_id)
        .order_by(ProjectMember.created_at, ProjectMember.id)
    ).all()
    return [_member_response(member) for member in members]


@router.post(
    "/{project_id}/members",
    response_model=ProjectMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_project_member(
    project_id: UUID,
    payload: ProjectMemberCreate,
    actor_membership: Annotated[ProjectMember, Depends(require_project_role("admin"))],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectMemberResponse:
    if payload.role == "admin" and actor_membership.role != "owner":
        raise HTTPException(status_code=403, detail="Only the owner can grant admin")
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None or not user.is_active:
        raise HTTPException(status_code=404, detail="Active user not found")
    existing = db.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user.id,
        )
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="User is already a project member")
    member = ProjectMember(
        project_id=project_id,
        user_id=user.id,
        role=payload.role,
        invited_by=actor_membership.user_id,
    )
    db.add(member)
    db.commit()
    db.refresh(member)
    return _member_response(member)


@router.patch("/{project_id}/members/{member_id}", response_model=ProjectMemberResponse)
def update_project_member(
    project_id: UUID,
    member_id: UUID,
    payload: ProjectMemberRoleUpdate,
    actor_membership: Annotated[ProjectMember, Depends(require_project_role("admin"))],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectMemberResponse:
    member = db.scalar(select(ProjectMember).where(
        ProjectMember.id == member_id,
        ProjectMember.project_id == project_id,
    ))
    if member is None:
        raise HTTPException(status_code=404, detail="Project member not found")
    if member.role == "owner":
        raise HTTPException(status_code=409, detail="The owner role cannot be changed here")
    if member.role == "admin" and actor_membership.role != "owner":
        raise HTTPException(status_code=403, detail="Only the owner can change an admin")
    if payload.role == "admin" and actor_membership.role != "owner":
        raise HTTPException(status_code=403, detail="Only the owner can grant admin")
    member.role = payload.role
    db.commit()
    db.refresh(member)
    return _member_response(member)


@router.delete(
    "/{project_id}/members/{member_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_project_member(
    project_id: UUID,
    member_id: UUID,
    actor_membership: Annotated[ProjectMember, Depends(require_project_role("admin"))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    member = db.scalar(select(ProjectMember).where(
        ProjectMember.id == member_id,
        ProjectMember.project_id == project_id,
    ))
    if member is None:
        raise HTTPException(status_code=404, detail="Project member not found")
    if member.role == "owner":
        raise HTTPException(status_code=409, detail="The owner cannot be removed")
    if member.role == "admin" and actor_membership.role != "owner":
        raise HTTPException(status_code=403, detail="Only the owner can remove an admin")
    db.delete(member)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
