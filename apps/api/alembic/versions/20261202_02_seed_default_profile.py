"""Seed the default anonymization profile.

Revision ID: 20261202_02
Revises: 20261202_01
"""
from alembic import op
import sqlalchemy as sa

revision = "20261202_02"
down_revision = "20261202_01"
branch_labels = None
depends_on = None

DEFAULT_PROFILE_ID = "7f6d2c8a-5e4b-4c1a-9d3f-2a8b6c4e1f90"


def upgrade() -> None:
    # Keep the JSONB literal explicit so Alembic can render offline SQL too.
    op.execute(
        """
        INSERT INTO anonymization_profiles (
            id, name, description, version, language,
            confidence_threshold, use_llm, llm_model, is_system, entity_policy
        )
        VALUES (
            '7f6d2c8a-5e4b-4c1a-9d3f-2a8b6c4e1f90'::uuid,
            'Profil standard',
            'Profil système initial pour démarrer l''anonymisation.',
            1, 'fr', 0.7, FALSE, NULL, TRUE, '{}'::jsonb
        )
        ON CONFLICT (id) DO NOTHING
        """
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "DELETE FROM anonymization_profiles "
            "WHERE id = :profile_id AND is_system = TRUE"
        ).bindparams(profile_id=DEFAULT_PROFILE_ID)
    )
