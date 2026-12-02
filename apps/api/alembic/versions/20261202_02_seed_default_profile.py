"""Seed the default anonymization profile.

Revision ID: 20261202_02
Revises: 20261202_01
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261202_02"
down_revision = "20261202_01"
branch_labels = None
depends_on = None

DEFAULT_PROFILE_ID = "7f6d2c8a-5e4b-4c1a-9d3f-2a8b6c4e1f90"


def upgrade() -> None:
    profiles = sa.table(
        "anonymization_profiles",
        sa.column("id", sa.Uuid()),
        sa.column("name", sa.String()),
        sa.column("description", sa.Text()),
        sa.column("version", sa.Integer()),
        sa.column("language", sa.String()),
        sa.column("confidence_threshold", sa.Float()),
        sa.column("use_llm", sa.Boolean()),
        sa.column("llm_model", sa.String()),
        sa.column("is_system", sa.Boolean()),
        sa.column("entity_policy", postgresql.JSONB()),
    )
    op.bulk_insert(
        profiles,
        [{
            "id": DEFAULT_PROFILE_ID,
            "name": "Profil standard",
            "description": "Profil système initial pour démarrer l'anonymisation.",
            "version": 1,
            "language": "fr",
            "confidence_threshold": 0.7,
            "use_llm": False,
            "llm_model": None,
            "is_system": True,
            "entity_policy": {},
        }],
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "DELETE FROM anonymization_profiles "
            "WHERE id = :profile_id AND is_system = TRUE"
        ).bindparams(profile_id=DEFAULT_PROFILE_ID)
    )
