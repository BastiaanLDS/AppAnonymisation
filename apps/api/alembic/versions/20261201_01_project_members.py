"""Add project membership and promote existing creators to owners.

Revision ID: 20261201_01
Revises: 772432a6de96
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261201_01"
down_revision: Union[str, None] = "772432a6de96"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "project_members",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("invited_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "role IN ('owner', 'admin', 'editor', 'reviewer', 'viewer')",
            name="ck_project_members_role",
        ),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invited_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "user_id",
                            name="uq_project_members_project_user"),
    )
    op.create_index("ix_project_members_project_id", "project_members",
                    ["project_id"], unique=False)
    op.create_index("ix_project_members_user_id", "project_members",
                    ["user_id"], unique=False)
    op.execute("""
        INSERT INTO project_members (id, project_id, user_id, role)
        SELECT gen_random_uuid(), id, created_by, 'owner'
        FROM projects
        ON CONFLICT (project_id, user_id) DO NOTHING
    """)


def downgrade() -> None:
    op.drop_index("ix_project_members_user_id", table_name="project_members")
    op.drop_index("ix_project_members_project_id", table_name="project_members")
    op.drop_table("project_members")
