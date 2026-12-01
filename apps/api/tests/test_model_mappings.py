"""Fast, database-independent checks for SQLAlchemy model mappings."""

import app.models  # noqa: F401 - importing registers every model on Base
from app.db.base import Base
from sqlalchemy.orm import configure_mappers


def test_all_model_mappers_configure() -> None:
    """Fail if a relationship target or back_populates reference is invalid."""
    configure_mappers()


def test_expected_models_are_registered() -> None:
    expected_tables = {
        "allow_deny_terms",
        "anonymization_profiles",
        "batches",
        "documents",
        "document_artifacts",
        "document_pages",
        "entities",
        "outbox_messages",
        "processing_jobs",
        "projects",
        "pseudonym_entries",
        "sessions",
        "users",
    }

    assert expected_tables <= set(Base.metadata.tables)


def test_back_populates_relationships_are_symmetric() -> None:
    configure_mappers()

    for mapper in Base.registry.mappers:
        for relationship in mapper.relationships:
            if relationship.back_populates is None:
                continue

            inverse = relationship.mapper.relationships[
                relationship.back_populates
            ]
            assert inverse.back_populates == relationship.key
