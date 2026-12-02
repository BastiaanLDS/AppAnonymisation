from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.api.routes.project_invitations import INVITATION_TTL, _token_digest
from app.schemas.invitations import ProjectInvitationCreate


def test_invitation_token_digest_is_sha256_hex() -> None:
    digest = _token_digest("one-time-secret")
    assert len(digest) == 64
    assert digest == _token_digest("one-time-secret")
    assert digest != _token_digest("another-secret")


def test_invitation_ttl_is_seven_days() -> None:
    assert INVITATION_TTL == timedelta(days=7)


def test_invitation_defaults_to_viewer() -> None:
    payload = ProjectInvitationCreate(email="Person@Example.com")
    assert payload.role == "viewer"


@pytest.mark.parametrize("role", ["owner", "superadmin", ""])
def test_invitation_rejects_unassignable_roles(role: str) -> None:
    with pytest.raises(ValidationError):
        ProjectInvitationCreate(email="person@example.com", role=role)


@pytest.mark.parametrize("role", ["admin", "editor", "reviewer", "viewer"])
def test_invitation_accepts_supported_roles(role: str) -> None:
    payload = ProjectInvitationCreate(email="person@example.com", role=role)
    assert payload.role == role
