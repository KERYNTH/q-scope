"""Fixtures for tests that need a real PostgreSQL database with the migrated schema."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_file_storage
from app.core.config import get_settings
from app.main import create_application
from app.storage.local_file_storage import LocalFileStorage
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


@pytest.fixture
def storage_root(tmp_path: Path) -> Path:
    return tmp_path / "storage"


@pytest.fixture
def make_client(storage_root: Path) -> Callable[..., TestClient]:
    """Build an API client whose uploads go to a temporary directory.

    Keyword arguments override settings for that client (e.g. max_upload_bytes=1000).
    """

    def build(**settings_overrides: Any) -> TestClient:
        application = create_application()
        application.dependency_overrides[get_file_storage] = lambda: LocalFileStorage(storage_root)
        if settings_overrides:
            patched_settings = get_settings().model_copy(update=settings_overrides)
            application.dependency_overrides[get_settings] = lambda: patched_settings
        return TestClient(application)

    return build
