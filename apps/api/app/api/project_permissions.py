from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.project import Project
from app.models.project_member import ProjectMember
from app.models.user import User

ROLE_HIERARCHY = {
    "viewer": 1,
    "reviewer": 2,
    "editor": 3,
    "admin": 4,
    "owner": 5,
}


def role_allows(actual_role: str, required_role: str) -> bool:
    """Return whether a project role grants the requested minimum capability."""
    return (
        actual_role in ROLE_HIERARCHY
        and required_role in ROLE_HIERARCHY
        and ROLE_HIERARCHY[actual_role] >= ROLE_HIERARCHY[required_role]
    )


def require_project_role(required_role: str):
    """Enforce active project membership for a project_id path parameter."""
    if required_role not in ROLE_HIERARCHY:
        raise ValueError(f"Unknown project role: {required_role}")

    def dependency(
        project_id: UUID,
        user: Annotated[User, Depends(get_current_user)],
        db: Annotated[Session, Depends(get_db)],
    ) -> ProjectMember:
        membership = db.scalar(
            select(ProjectMember)
            .join(Project, Project.id == ProjectMember.project_id)
            .where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == user.id,
                Project.deleted_at.is_(None),
            )
        )
        if membership is None or not role_allows(membership.role, required_role):
            raise HTTPException(status_code=404, detail="Project not found")
        return membership

    return dependency
