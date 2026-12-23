"""Track rejected correction proposals.

Revision ID: 20261223_06
Revises: 20261223_05
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261223_06"
down_revision: Union[str, None] = "20261223_05"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("entity_reviews", sa.Column("rejected_by", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("entity_reviews", sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key("fk_entity_reviews_rejected_by_users", "entity_reviews", "users", ["rejected_by"], ["id"], ondelete="RESTRICT")
    op.create_check_constraint("ck_entity_reviews_rejected_pair", "entity_reviews", "(rejected_by IS NULL AND rejected_at IS NULL) OR (rejected_by IS NOT NULL AND rejected_at IS NOT NULL)")
    op.create_check_constraint("ck_entity_reviews_single_decision", "entity_reviews", "NOT (applied_at IS NOT NULL AND rejected_at IS NOT NULL)")


def downgrade() -> None:
    op.drop_constraint("ck_entity_reviews_single_decision", "entity_reviews", type_="check")
    op.drop_constraint("ck_entity_reviews_rejected_pair", "entity_reviews", type_="check")
    op.drop_constraint("fk_entity_reviews_rejected_by_users", "entity_reviews", type_="foreignkey")
    op.drop_column("entity_reviews", "rejected_at")
    op.drop_column("entity_reviews", "rejected_by")
