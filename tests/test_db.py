"""Data layer (T-4, D-003): engine PRAGMAs, transactions, Alembic on an empty database."""

from pathlib import Path

import pytest
from flask import Flask
from sqlalchemy import insert, inspect, select, text

from app import db
from app.models import items


def test_migrate_empty_database(tmp_path: Path) -> None:
    path = tmp_path / "fresh.db"
    db.upgrade(path, quiet=True)
    assert db.current_revision(path) == "0001"
    engine = db.make_engine(path, pooled=False)
    try:
        insp = inspect(engine)
        assert "items" in insp.get_table_names()
        cols = {c["name"]: c for c in insp.get_columns("items")}
        assert set(cols) == {"id", "sub", "title", "created_at"}
        assert cols["sub"]["nullable"] is False
        assert any(ix["column_names"] == ["sub"] for ix in insp.get_indexes("items"))
    finally:
        engine.dispose()


def test_migrate_twice_is_a_no_op(tmp_path: Path) -> None:
    path = tmp_path / "again.db"
    db.upgrade(path, quiet=True)
    db.upgrade(path, quiet=True)
    assert db.current_revision(path) == "0001"


def test_migrate_command(app: Flask) -> None:
    result = app.test_cli_runner().invoke(args=["migrate"])
    assert result.exit_code == 0, result.output
    assert "-> 0001" in result.output
    again = app.test_cli_runner().invoke(args=["migrate"])
    assert "up to date (revision 0001)" in again.output


def test_every_connection_has_pragmas(tmp_path: Path) -> None:
    with db.connect(tmp_path / "p.db") as conn:
        assert conn.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
        assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        assert conn.exec_driver_sql("PRAGMA busy_timeout").scalar() == 5000


def test_relative_path_is_under_repo_root() -> None:
    assert db.resolve_path("instance/app.db") == db.ROOT_DIR / "instance" / "app.db"
    absolute = Path(db.ROOT_DIR.anchor) / "data" / "x.db"
    assert db.resolve_path(str(absolute)) == absolute


def test_transaction_commits_and_rolls_back(tmp_path: Path) -> None:
    path = tmp_path / "tx.db"
    db.upgrade(path, quiet=True)
    row = {"sub": "usr_1", "title": "a", "created_at": db.utcnow()}
    with db.connect(path) as conn:
        with db.transaction(conn):
            conn.execute(insert(items).values(**row))
        with pytest.raises(RuntimeError), db.transaction(conn):
            conn.execute(insert(items).values(**row))
            raise RuntimeError("boom")
        assert conn.execute(select(items.c.title)).scalars().all() == ["a"]


def test_request_connection_is_closed_after_request(app: Flask) -> None:
    db.upgrade(app.config["DATABASE_PATH"], quiet=True)
    with app.app_context():
        conn = db.get_db()
        assert db.get_db() is conn
        assert conn.execute(text("SELECT count(*) FROM items")).scalar() == 0
    assert conn.closed


def test_models_match_migrations(tmp_path: Path) -> None:
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app.models import metadata

    path = tmp_path / "cmp.db"
    db.upgrade(path, quiet=True)
    with db.connect(path) as conn:
        assert compare_metadata(MigrationContext.configure(conn), metadata) == []
