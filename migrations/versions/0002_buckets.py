"""Buckets, players, slips and draws; drop the template's example `items` table.

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index("ix_items_sub", table_name="items")
    op.drop_table("items")

    op.create_table(
        "buckets",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("code", sa.Text, nullable=False, unique=True),
        sa.Column("host_sub", sa.Text, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="live"),
        sa.Column("accepting", sa.Boolean, nullable=False, server_default="1"),
        sa.Column("replace_draws", sa.Boolean, nullable=False, server_default="0"),
        sa.Column("show_authors", sa.Boolean, nullable=False, server_default="0"),
        sa.Column("rev", sa.Integer, nullable=False, server_default="1"),
        sa.Column("current_draw_id", sa.Integer, nullable=True),
        sa.Column("created_at", sa.Text, nullable=False),
        sa.Column("expires_at", sa.Text, nullable=False),
        sa.Column("ended_at", sa.Text, nullable=True),
        sa.CheckConstraint("status IN ('live', 'ended')", name="ck_buckets_status"),
    )
    op.create_index("ix_buckets_host_sub", "buckets", ["host_sub"])

    op.create_table(
        "players",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "bucket_id",
            sa.Integer,
            sa.ForeignKey("buckets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("nickname", sa.Text, nullable=False),
        sa.Column("sub", sa.Text, nullable=True),
        sa.Column("joined_at", sa.Text, nullable=False),
        sa.Column("removed_at", sa.Text, nullable=True),
    )
    op.create_index("ix_players_bucket_id", "players", ["bucket_id"])

    op.create_table(
        "slips",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "bucket_id",
            sa.Integer,
            sa.ForeignKey("buckets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "player_id",
            sa.Integer,
            sa.ForeignKey("players.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("author", sa.Text, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("state", sa.Text, nullable=False, server_default="in"),
        sa.Column("created_at", sa.Text, nullable=False),
        sa.CheckConstraint("state IN ('in', 'out')", name="ck_slips_state"),
    )
    op.create_index("ix_slips_bucket_state", "slips", ["bucket_id", "state"])

    op.create_table(
        "draws",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "bucket_id",
            sa.Integer,
            sa.ForeignKey("buckets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "slip_id",
            sa.Integer,
            sa.ForeignKey("slips.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("drawn_at", sa.Text, nullable=False),
    )
    op.create_index("ix_draws_bucket_id", "draws", ["bucket_id"])


def downgrade() -> None:
    op.drop_index("ix_draws_bucket_id", table_name="draws")
    op.drop_table("draws")
    op.drop_index("ix_slips_bucket_state", table_name="slips")
    op.drop_table("slips")
    op.drop_index("ix_players_bucket_id", table_name="players")
    op.drop_table("players")
    op.drop_index("ix_buckets_host_sub", table_name="buckets")
    op.drop_table("buckets")
    op.create_table(
        "items",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("sub", sa.Text, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("created_at", sa.Text, nullable=False),
    )
    op.create_index("ix_items_sub", "items", ["sub"])
