"""Saved slips: a signed-in user's list to reuse in later buckets (D-010).

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "saved_slips",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("sub", sa.Text, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("saved_at", sa.Text, nullable=False),
        sa.UniqueConstraint("sub", "body", name="uq_saved_slips_sub_body"),
    )
    op.create_index("ix_saved_slips_sub_saved_at", "saved_slips", ["sub", "saved_at"])


def downgrade() -> None:
    op.drop_index("ix_saved_slips_sub_saved_at", table_name="saved_slips")
    op.drop_table("saved_slips")
