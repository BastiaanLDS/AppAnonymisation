from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.projects import (
    ProjectCreate,
    ProjectMemberCreate,
    ProjectMemberRoleUpdate,
    ProjectUpdate,
)


def test_project_create_trims_name() -> None:
    payload = ProjectCreate(name="  Dossier client  ", profile_id=uuid4())
    assert payload.name == "Dossier client"


@pytest.mark.parametrize("name", ["", "   "])
def test_project_create_rejects_blank_name(name: str) -> None:
    with pytest.raises(ValidationError):
        ProjectCreate(name=name, profile_id=uuid4())


def test_project_update_trims_name_and_allows_omitted_fields() -> None:
    payload = ProjectUpdate(name="  Projet  ")
    assert payload.model_dump(exclude_unset=True) == {"name": "Projet"}


@pytest.mark.parametrize("payload", [{"name": None}, {"name": "  "}, {"profile_id": None}])
def test_project_update_rejects_null_or_blank_required_values(payload: dict) -> None:
    with pytest.raises(ValidationError):
        ProjectUpdate.model_validate(payload)


@pytest.mark.parametrize("role", ["owner", "superadmin", ""])
def test_member_creation_rejects_unassignable_roles(role: str) -> None:
    with pytest.raises(ValidationError):
        ProjectMemberCreate(email="member@example.com", role=role)


@pytest.mark.parametrize("role", ["owner", "superadmin", ""])
def test_member_role_update_rejects_unassignable_roles(role: str) -> None:
    with pytest.raises(ValidationError):
        ProjectMemberRoleUpdate(role=role)


def test_member_creation_defaults_to_viewer() -> None:
    payload = ProjectMemberCreate(email="member@example.com")
    assert payload.role == "viewer"
