"""Table definitions used by queries (SQLAlchemy Core, no ORM; D-003).

Keep these in step with `migrations/versions/`. Every user-owned row is keyed by the
portal `sub` (`usr_...`), never by email.
"""

from sqlalchemy import Column, Index, Integer, MetaData, Table, Text

metadata = MetaData()

# Example table (T-4); the T-5 example feature counts rows per user against an integer
# entitlement. Delete it with the example feature, or rename it for your app.
items = Table(
    "items",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("sub", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    Index("ix_items_sub", "sub"),
)
