"""Store first and last names separately.

Revision ID: 20261223_04
Revises: 20261223_03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261223_04"
down_revision: Union[str, None] = "20261223_03"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("first_name", sa.String(length=120), nullable=True))
    op.add_column("users", sa.Column("last_name", sa.String(length=120), nullable=True))
    op.execute(
        """
        UPDATE users
        SET first_name = split_part(trim(full_name), ' ', 1),
            last_name = NULLIF(
                trim(substr(trim(full_name), length(split_part(trim(full_name), ' ', 1)) + 1)),
                ''
            )
        WHERE first_name IS NULL
        """
    )


def downgrade() -> None:
    op.drop_column("users", "last_name")
    op.drop_column("users", "first_name")
