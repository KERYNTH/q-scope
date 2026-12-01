"""Helpers for creating, migrating and emptying PostgreSQL databases used by tests."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.core.config import Settings

BACKEND_ROOT = Path(__file__).resolve().parents[1]
ADMINISTRATION_DATABASE_NAME = "postgres"
TABLES_EXCLUDED_FROM_CLEANUP = ("alembic_version",)


def build_database_url(database_name: str) -> str:
    """Connection URL for `database_name`, using the same host/user/password as the application."""
    settings = Settings().model_copy(update={"database_name": database_name})
    return settings.database_url


def create_database_if_missing(database_name: str) -> None:
    """Create `database_name`; needs CREATE DATABASE permission (compose and CI users have it)."""
    engine = create_engine(
        build_database_url(ADMINISTRATION_DATABASE_NAME), isolation_level="AUTOCOMMIT"
    )
    with engine.connect() as connection:
        exists = connection.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": database_name}
        ).scalar()
        if not exists:
            connection.execute(text(f'CREATE DATABASE "{database_name}"'))
    engine.dispose()


def drop_database_if_exists(database_name: str) -> None:
    engine = create_engine(
        build_database_url(ADMINISTRATION_DATABASE_NAME), isolation_level="AUTOCOMMIT"
    )
    with engine.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{database_name}" WITH (FORCE)'))
    engine.dispose()


def alembic_config_for(database_url: str) -> Config:
    """Alembic configuration pointing at `database_url` instead of the application's database."""
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    config.attributes["database_url"] = database_url
    return config


def upgrade_to_head(database_url: str) -> None:
    command.upgrade(alembic_config_for(database_url), "head")


def downgrade_to_base(database_url: str) -> None:
    command.downgrade(alembic_config_for(database_url), "base")


def empty_all_tables(database_url: str) -> None:
    """Delete all rows from every application table.

    The audit_logs triggers deliberately block TRUNCATE and DELETE, so they are disabled for
    this one test-only statement block and re-enabled before it commits.
    """
    engine = create_engine(database_url)
    with engine.begin() as connection:
        table_names = [
            row[0]
            for row in connection.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            )
            if row[0] not in TABLES_EXCLUDED_FROM_CLEANUP
        ]
        if not table_names:
            return
        quoted = ", ".join(f'"{name}"' for name in table_names)
        connection.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER USER"))
        connection.execute(text(f"TRUNCATE {quoted} CASCADE"))
        connection.execute(text("ALTER TABLE audit_logs ENABLE TRIGGER USER"))
    engine.dispose()
