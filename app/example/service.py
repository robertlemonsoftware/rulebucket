"""Data access for the example feature (SQLAlchemy Core, rows keyed by portal `sub`)."""

from collections.abc import Sequence

from sqlalchemy import Connection, Row, func, insert, select

from app.db import transaction, utcnow
from app.models import items

FEATURE_KEY = "example_feature"  # yes/no entitlement on the portal
LIMIT_KEY = "example_max_items"  # number entitlement on the portal
MAX_TITLE = 100


def clean_title(raw: str) -> str | None:
    """Trimmed title, or None if blank or longer than MAX_TITLE."""
    title = raw.strip()
    return title if 0 < len(title) <= MAX_TITLE else None


def list_items(conn: Connection, sub: str) -> Sequence[Row[int, str, str]]:
    query = (
        select(items.c.id, items.c.title, items.c.created_at)
        .where(items.c.sub == sub)
        .order_by(items.c.id)
    )
    return conn.execute(query).all()


def count_items(conn: Connection, sub: str) -> int:
    query = select(func.count()).select_from(items).where(items.c.sub == sub)
    return int(conn.scalar(query) or 0)


def add_item(conn: Connection, sub: str, title: str, *, limit: int) -> bool:
    """Insert unless the user already has `limit` items. Count and insert run in one
    BEGIN IMMEDIATE transaction, so two requests at once can't both squeeze in."""
    with transaction(conn):
        if count_items(conn, sub) >= limit:
            return False
        conn.execute(insert(items).values(sub=sub, title=title, created_at=utcnow()))
    return True
