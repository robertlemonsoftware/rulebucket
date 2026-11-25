"""Table definitions used by queries (SQLAlchemy Core, no ORM).

Keep these in step with `migrations/versions/`. Hosts are keyed by the portal `sub`
(`usr_...`), never by email. Players may be guests, so `players.sub` is optional.
"""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
)

metadata = MetaData()

# A bucket is one lobby: a host, a join code, and the slips players put in it.
buckets = Table(
    "buckets",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("code", Text, nullable=False, unique=True),
    Column("host_sub", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("status", Text, nullable=False, server_default="live"),
    Column("accepting", Boolean, nullable=False, server_default="1"),
    Column("replace_draws", Boolean, nullable=False, server_default="0"),
    Column("show_authors", Boolean, nullable=False, server_default="0"),  # anonymous (D-007)
    # Kinds players may add, comma-separated (D-009); service.ALL_KINDS is the default.
    Column("kinds", Text, nullable=False, server_default="rule,consequence,question,dare,other"),
    # Bumped on every change; pollers compare it to skip unchanged state (D-003).
    Column("rev", Integer, nullable=False, server_default="1"),
    Column("current_draw_id", Integer, nullable=True),
    Column("created_at", Text, nullable=False),
    Column("expires_at", Text, nullable=False),
    Column("ended_at", Text, nullable=True),
    CheckConstraint("status IN ('live', 'ended')", name="ck_buckets_status"),
    Index("ix_buckets_host_sub", "host_sub"),
)

players = Table(
    "players",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("bucket_id", Integer, ForeignKey("buckets.id", ondelete="CASCADE"), nullable=False),
    Column("nickname", Text, nullable=False),
    Column("sub", Text, nullable=True),
    Column("joined_at", Text, nullable=False),
    Column("removed_at", Text, nullable=True),
    Index("ix_players_bucket_id", "bucket_id"),
)

slips = Table(
    "slips",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("bucket_id", Integer, ForeignKey("buckets.id", ondelete="CASCADE"), nullable=False),
    Column("player_id", Integer, ForeignKey("players.id", ondelete="SET NULL"), nullable=True),
    Column("author", Text, nullable=False),  # nickname at the time, kept if the player goes
    Column("kind", Text, nullable=False),
    Column("body", Text, nullable=False),
    Column("state", Text, nullable=False, server_default="in"),
    Column("created_at", Text, nullable=False),
    CheckConstraint("state IN ('in', 'out')", name="ck_slips_state"),
    Index("ix_slips_bucket_state", "bucket_id", "state"),
)

draws = Table(
    "draws",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("bucket_id", Integer, ForeignKey("buckets.id", ondelete="CASCADE"), nullable=False),
    Column("slip_id", Integer, ForeignKey("slips.id", ondelete="CASCADE"), nullable=False),
    Column("drawn_at", Text, nullable=False),
    Index("ix_draws_bucket_id", "bucket_id"),
)

# A signed-in user's slips kept for later buckets (D-010). Guests keep theirs in the
# browser instead, so every row here belongs to a portal `sub`.
saved_slips = Table(
    "saved_slips",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("sub", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("body", Text, nullable=False),
    Column("saved_at", Text, nullable=False),
    UniqueConstraint("sub", "body", name="uq_saved_slips_sub_body"),
    Index("ix_saved_slips_sub_saved_at", "sub", "saved_at"),
)
