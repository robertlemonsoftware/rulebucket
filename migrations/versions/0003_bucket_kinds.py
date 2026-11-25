"""Per-bucket list of slip kinds players may add (D-009).

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALL_KINDS = "rule,consequence,question,dare,other"


def upgrade() -> None:
    op.add_column("buckets", sa.Column("kinds", sa.Text, nullable=False, server_default=ALL_KINDS))


def downgrade() -> None:
    with op.batch_alter_table("buckets") as batch:
        batch.drop_column("kinds")
