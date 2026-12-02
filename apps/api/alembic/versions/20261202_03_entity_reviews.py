"""Add entity review history.

Revision ID: 20261202_03
Revises: 20261202_02
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261202_03"
down_revision: Union[str, None] = "20261202_02"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "entity_reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("proposed_surface_text", sa.Text(), nullable=True),
        sa.Column("proposed_entity_type", sa.String(length=64), nullable=True),
        sa.Column("proposed_normalized_value", sa.Text(), nullable=True),
        sa.Column("proposed_strategy", sa.String(length=32), nullable=True),
        sa.Column("proposed_replacement", sa.Text(), nullable=True),
        sa.Column("applied_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('approve', 'reject', 'propose_correction', 'comment')",
            name="ck_entity_reviews_action",
        ),
        sa.CheckConstraint(
            "action != 'propose_correction' OR "
            "(proposed_surface_text IS NOT NULL OR "
            "proposed_entity_type IS NOT NULL OR "
            "proposed_normalized_value IS NOT NULL OR "
            "proposed_strategy IS NOT NULL OR "
            "proposed_replacement IS NOT NULL)",
            name="ck_entity_reviews_correction_payload",
        ),
        sa.CheckConstraint(
            "(applied_by IS NULL AND applied_at IS NULL) OR "
            "(applied_by IS NOT NULL AND applied_at IS NOT NULL)",
            name="ck_entity_reviews_applied_pair",
        ),
        sa.ForeignKeyConstraint(
            ["entity_id"], ["entities.id"], ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["users.id"], ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["applied_by"], ["users.id"], ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_entity_reviews_entity_id", "entity_reviews", ["entity_id"])
    op.create_index("ix_entity_reviews_actor_id", "entity_reviews", ["actor_id"])
    op.create_index(
        "ix_entity_reviews_entity_created",
        "entity_reviews", ["entity_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_entity_reviews_entity_created", table_name="entity_reviews")
    op.drop_index("ix_entity_reviews_actor_id", table_name="entity_reviews")
    op.drop_index("ix_entity_reviews_entity_id", table_name="entity_reviews")
    op.drop_table("entity_reviews")
