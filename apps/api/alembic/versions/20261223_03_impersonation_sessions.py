"""Track administrator identity on impersonated sessions.

Revision ID: 20261223_03
Revises: 20261223_02
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261223_03"
down_revision: Union[str, None] = "20261223_02"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "sessions",
        sa.Column("impersonator_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_sessions_impersonator_id_users",
        "sessions",
        "users",
        ["impersonator_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_sessions_impersonator_id", "sessions", ["impersonator_id"])


def downgrade() -> None:
    op.drop_index("ix_sessions_impersonator_id", table_name="sessions")
    op.drop_constraint("fk_sessions_impersonator_id_users", "sessions", type_="foreignkey")
    op.drop_column("sessions", "impersonator_id")
