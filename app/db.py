"""Database engine, request-scoped connection and migrations (D-003: SQLAlchemy Core + Alembic).

One SQLite file per app at DATABASE_PATH, keyed by the portal `sub` (never email).
Every connection gets the PRAGMAs below. Connections run in autocommit mode; wrap
multi-statement writes in `transaction()`, which uses BEGIN IMMEDIATE so concurrent
writers wait on busy_timeout instead of failing on a lock upgrade.

Tables used by queries live in `app/models.py`. Schema changes are Alembic revisions
in `migrations/versions/`, applied with `flask --app wsgi migrate`.

Template-owned plumbing (change it in the template, not in apps).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import click
from flask import Flask, current_app, g
from flask.cli import with_appcontext
from sqlalchemy import Connection, Engine, create_engine, event
from sqlalchemy.pool import NullPool

ROOT_DIR = Path(__file__).resolve().parent.parent
MIGRATIONS_DIR = ROOT_DIR / "migrations"

PRAGMAS = (
    "PRAGMA journal_mode=WAL",
    "PRAGMA foreign_keys=ON",
    "PRAGMA busy_timeout=5000",
)

_ENGINE_KEY = "app_db_engine"


def utcnow() -> str:
    """Current time as ISO 8601 UTC, e.g. `2026-11-17T20:48:00Z`."""
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def resolve_path(path: str | Path) -> Path:
    """DATABASE_PATH as an absolute path; relative paths are under the repo folder."""
    candidate = Path(path)
    return candidate if candidate.is_absolute() else ROOT_DIR / candidate


def database_url(path: str | Path) -> str:
    return f"sqlite+pysqlite:///{resolve_path(path).as_posix()}"


def _set_pragmas(dbapi_connection: Any, _record: Any) -> None:
    cursor = dbapi_connection.cursor()
    try:
        for pragma in PRAGMAS:
            cursor.execute(pragma)
    finally:
        cursor.close()


def make_engine(path: str | Path, *, pooled: bool = True) -> Engine:
    """Engine for the SQLite file at `path`, PRAGMAs on every connection, no implicit BEGIN."""
    extra: dict[str, Any] = {} if pooled else {"poolclass": NullPool}
    engine = create_engine(database_url(path), isolation_level="AUTOCOMMIT", **extra)
    event.listen(engine, "connect", _set_pragmas)
    return engine


def connect(path: str | Path) -> Connection:
    """Standalone, unpooled connection (CLI, tests). Close it when done."""
    return make_engine(path, pooled=False).connect()


@contextmanager
def transaction(conn: Connection) -> Iterator[Connection]:
    """`with transaction(conn):` wraps statements in BEGIN IMMEDIATE / COMMIT."""
    conn.exec_driver_sql("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.exec_driver_sql("ROLLBACK")
        raise
    conn.exec_driver_sql("COMMIT")


def get_engine(app: Flask | None = None) -> Engine:
    engine: Engine = (app or current_app).extensions[_ENGINE_KEY]
    return engine


def get_db() -> Connection:
    """The request-scoped connection, opened on first use and closed at teardown."""
    if "db" not in g:
        g.db = get_engine().connect()
    conn: Connection = g.db
    return conn


def close_db(_exc: BaseException | None = None) -> None:
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


# --- migrations ----------------------------------------------------------------------


def alembic_config(path: str | Path, *, quiet: bool = False) -> Any:
    from alembic.config import Config as AlembicConfig

    cfg = AlembicConfig(str(ROOT_DIR / "alembic.ini"))
    cfg.attributes["configure_logger"] = not quiet
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", database_url(path))
    return cfg


def upgrade(path: str | Path, revision: str = "head", *, quiet: bool = False) -> None:
    """Apply Alembic migrations to the SQLite file at `path`, creating it if needed."""
    from alembic import command

    resolve_path(path).parent.mkdir(parents=True, exist_ok=True)
    command.upgrade(alembic_config(path, quiet=quiet), revision)


def current_revision(path: str | Path) -> str | None:
    from alembic.runtime.migration import MigrationContext

    engine = make_engine(path, pooled=False)
    try:
        with engine.connect() as conn:
            rev: str | None = MigrationContext.configure(conn).get_current_revision()
            return rev
    finally:
        engine.dispose()


@click.command("migrate")
@with_appcontext
@click.option("--revision", default="head", show_default=True, help="Target Alembic revision.")
def migrate_command(revision: str) -> None:
    """Apply pending Alembic migrations to DATABASE_PATH."""
    path = current_app.config["DATABASE_PATH"]
    before = current_revision(path)
    upgrade(path, revision)
    after = current_revision(path)
    if before == after:
        click.echo(f"database is up to date (revision {after})")
    else:
        click.echo(f"migrated {before or 'empty'} -> {after}")


def init_db(app: Flask) -> None:
    resolve_path(app.config["DATABASE_PATH"]).parent.mkdir(parents=True, exist_ok=True)
    app.extensions[_ENGINE_KEY] = make_engine(app.config["DATABASE_PATH"])
    app.teardown_appcontext(close_db)
    app.cli.add_command(migrate_command)
