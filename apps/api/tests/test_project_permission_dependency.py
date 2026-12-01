from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.project_permissions import (
    ROLE_HIERARCHY,
    require_project_role,
    role_allows,
)


class StubSession:
    def __init__(self, membership=None):
        self.membership = membership
        self.statement = None

    def scalar(self, statement):
        self.statement = statement
        return self.membership


@pytest.mark.parametrize(
    ("actual_role", "expected_access"),
    [
        ("viewer", [True, False, False, False, False]),
        ("reviewer", [True, True, False, False, False]),
        ("editor", [True, True, True, False, False]),
        ("admin", [True, True, True, True, False]),
        ("owner", [True, True, True, True, True]),
    ],
)
def test_project_role_dependency_enforces_every_role_level(
    actual_role: str, expected_access: list[bool]
) -> None:
    project_id = uuid4()
    user = SimpleNamespace(id=uuid4())
    membership = SimpleNamespace(
        project_id=project_id,
        user_id=user.id,
        role=actual_role,
    )
    db = StubSession(membership)

    for (required_role, _), allowed in zip(ROLE_HIERARCHY.items(), expected_access):
        dependency = require_project_role(required_role)
        if allowed:
            assert dependency(project_id=project_id, user=user, db=db) is membership
        else:
            with pytest.raises(HTTPException) as exc:
                dependency(project_id=project_id, user=user, db=db)
            assert exc.value.status_code == 404


@pytest.mark.parametrize("required_role", list(ROLE_HIERARCHY))
@pytest.mark.parametrize("reason", ["not_a_member", "archived_project"])
def test_project_role_dependency_hides_unavailable_projects(
    required_role: str, reason: str
) -> None:
    # The query returns no membership for both cases: callers cannot distinguish them.
    del reason
    dependency = require_project_role(required_role)
    db = StubSession()
    with pytest.raises(HTTPException) as exc:
        dependency(
            project_id=uuid4(),
            user=SimpleNamespace(id=uuid4()),
            db=db,
        )
    assert exc.value.status_code == 404
    assert exc.value.detail == "Project not found"
    assert db.statement is not None
    sql = str(db.statement).lower()
    assert "join projects" in sql
    assert "projects.deleted_at is null" in sql


def test_project_role_dependency_rejects_unknown_required_role() -> None:
    with pytest.raises(ValueError, match="Unknown project role"):
        require_project_role("superuser")


def test_role_hierarchy_rejects_unknown_membership_role() -> None:
    assert not role_allows("superuser", "viewer")
    assert not role_allows("owner", "superuser")
