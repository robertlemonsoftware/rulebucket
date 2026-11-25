"""Alembic environment for the app database (D-003).

`flask migrate` and the tests set the URL through `app.db.alembic_config`. When the
`alembic` CLI is used directly, the URL falls back to DATABASE_PATH from the app
config (`.env` in development).
"""

from logging.config import fileConfig
from typing import Any

from alembic import context
from sqlalchemy import create_engine, event

from app.models import metadata

config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)


def _url() -> str:
    url = config.get_main_option("sqlalchemy.url")
    if url:
        return url
    from dotenv import load_dotenv

    from app import create_app
    from app.db import database_url

    load_dotenv()
    return database_url(create_app().config["DATABASE_PATH"])


def _pragmas_and_transactions(dbapi_connection: Any, _record: Any) -> None:
    # Let SQLAlchemy own transactions so each migration (DDL included) is atomic.
    dbapi_connection.isolation_level = None
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


def run_migrations_online() -> None:
    engine = create_engine(_url())
    event.listen(engine, "connect", _pragmas_and_transactions)

    @event.listens_for(engine, "begin")
    def _begin(conn: Any) -> None:
        conn.exec_driver_sql("BEGIN IMMEDIATE")

    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=metadata,
            transactional_ddl=True,  # SQLite supports it; Alembic assumes not
            render_as_batch=True,  # SQLite needs table rebuilds for most ALTERs
            transaction_per_migration=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline (--sql) migrations are not supported.")
run_migrations_online()
