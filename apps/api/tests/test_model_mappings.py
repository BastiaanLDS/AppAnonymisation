"""Database-independent checks for SQLAlchemy model mappings."""

import app.models  # noqa: F401
from app.db.base import Base
from app.models.user import User
from app.models.session import Session as UserSession
from app.schemas.auth import AdminUserUpdateRequest, RegisterRequest
from sqlalchemy.orm import configure_mappers


def test_all_model_mappers_configure() -> None:
    configure_mappers()


def test_expected_models_are_registered() -> None:
    expected_tables = {
        "allow_deny_terms", "anonymization_profiles", "audit_logs", "batches", "documents",
        "document_artifacts", "document_pages", "entities", "entity_reviews", "outbox_messages",
        "processing_jobs", "projects", "project_invitations", "project_members",
        "pseudonym_entries", "sessions", "users",
    }
    assert expected_tables <= set(Base.metadata.tables)


def test_back_populates_relationships_are_symmetric() -> None:
    configure_mappers()
    for mapper in Base.registry.mappers:
        for relationship in mapper.relationships:
            if relationship.back_populates is None:
                continue
            inverse = relationship.mapper.relationships[relationship.back_populates]
            assert inverse.back_populates == relationship.key



def test_user_model_contains_global_account_governance_fields() -> None:
    assert {"global_role", "approval_status", "approved_by", "approved_at", "last_login_at", "first_name", "last_name"} <= set(User.__table__.columns.keys())


def test_registration_requires_strong_password() -> None:
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        RegisterRequest(email="person@example.com", first_name="Person", last_name="Test", password="short")
    payload = RegisterRequest(
        email="person@example.com",
        first_name="Person",
        last_name="Test",
        password="Correct-Horse-Battery-2026!",
    )
    assert payload.email == "person@example.com"


def test_admin_role_schema_rejects_unknown_global_roles() -> None:
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        AdminUserUpdateRequest(global_role="owner")



def test_sessions_store_the_real_impersonator_identity() -> None:
    assert "impersonator_id" in UserSession.__table__.columns
