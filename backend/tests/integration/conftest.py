"""Fixtures for tests that need a real PostgreSQL database with the migrated schema."""

from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tests.database_support import (
    build_database_url,
    create_database_if_missing,
    empty_all_tables,
    upgrade_to_head,
)

TEST_DATABASE_NAME = "qscope_test"


@pytest.fixture(scope="session", autouse=True)
def migrated_test_database_url() -> str:
    """Create the test database if needed and bring it to the latest migration."""
    database_url = build_database_url(TEST_DATABASE_NAME)
    create_database_if_missing(TEST_DATABASE_NAME)
    upgrade_to_head(database_url)
    empty_all_tables(database_url)  # start clean even if an earlier run or manual check left rows
    return database_url


@pytest.fixture(autouse=True)
def empty_database_after_each_test(migrated_test_database_url: str) -> Iterator[None]:
    yield
    empty_all_tables(migrated_test_database_url)


@pytest.fixture
def database_session(migrated_test_database_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_test_database_url)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    engine.dispose()


@contextmanager
def expect_database_rejection(session: Session) -> Iterator[None]:
    """Assert that the enclosed statements are rejected by a database constraint or trigger."""
    with pytest.raises(IntegrityError):
        yield
        session.flush()
    session.rollback()
