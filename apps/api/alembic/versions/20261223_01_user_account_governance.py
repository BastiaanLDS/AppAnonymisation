"""Add global account roles and registration approval state.

Revision ID: 20261223_01
Revises: 20261202_03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa\nfrom sqlalchemy.dialects import postgresql

revision: str = "20261223_01"
down_revision: Union[str, None] = "20261202_03"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("global_role", sa.String(length=32), server_default="user", nullable=False),
    )
    op.add_column(
        "users",
        sa.Column("approval_status", sa.String(length=32), server_default="approved", nullable=False),
    )
    op.add_column(
        "users",
        sa.Column("approved_by", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_users_approved_by_users", "users", "users",
        ["approved_by"], ["id"], ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_users_global_role",
        "users",
        "global_role IN ('user', 'super_admin')",
    )
    op.create_check_constraint(
        "ck_users_approval_status",
        "users",
        "approval_status IN ('pending', 'approved', 'rejected')",
    )
    op.execute(
        """
        UPDATE users
        SET global_role = 'super_admin'
        WHERE lower(email) = 'bastiaan.vrijhof@cabinetlds.com'
        """
    )


def downgrade() -> None:
    op.drop_constraint("ck_users_approval_status", "users", type_="check")
    op.drop_constraint("ck_users_global_role", "users", type_="check")
    op.drop_constraint("fk_users_approved_by_users", "users", type_="foreignkey")
    op.drop_column("users", "approved_at")
    op.drop_column("users", "approved_by")
    op.drop_column("users", "approval_status")
    op.drop_column("users", "global_role")
