"""Migrations are reversible and always describe exactly what the ORM models describe."""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from app.models import Base
from tests.database_support import (
    build_database_url,
    create_database_if_missing,
    downgrade_to_base,
    drop_database_if_exists,
    upgrade_to_head,
)

SCRATCH_DATABASE_NAME = "qscope_migration_scratch"
EXPECTED_TABLES = {
    "accounts",
    "audit_logs",
    "datasets",
    "graphs",
    "import_validation_errors",
    "processing_jobs",
    "transactions",
    "users",
}


def test_models_and_migrations_describe_the_same_schema(migrated_test_database_url: str) -> None:
    engine = create_engine(migrated_test_database_url)
    with engine.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    engine.dispose()
    assert differences == []


def test_upgrade_downgrade_upgrade_round_trip() -> None:
    drop_database_if_exists(SCRATCH_DATABASE_NAME)
    create_database_if_missing(SCRATCH_DATABASE_NAME)
    database_url = build_database_url(SCRATCH_DATABASE_NAME)
    try:
        upgrade_to_head(database_url)
        engine = create_engine(database_url)
        assert set(inspect(engine).get_table_names()) >= EXPECTED_TABLES

        downgrade_to_base(database_url)
        remaining = set(inspect(engine).get_table_names()) - {"alembic_version"}
        assert remaining == set()
        with engine.connect() as connection:
            leftover_functions = connection.execute(
                text(
                    "SELECT count(*) FROM pg_proc WHERE proname = 'audit_logs_reject_modification'"
                )
            ).scalar()
        assert leftover_functions == 0

        upgrade_to_head(database_url)
        assert set(inspect(engine).get_table_names()) >= EXPECTED_TABLES
        engine.dispose()
    finally:
        drop_database_if_exists(SCRATCH_DATABASE_NAME)
