"""Shared test fixtures."""

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

# Must be set before the application module is imported.
os.environ.setdefault("QSCOPE_ENVIRONMENT", "test")
# Tests always use their own database so a developer's data is never touched.
os.environ["QSCOPE_DATABASE_NAME"] = "qscope_test"

from app.main import create_application


@pytest.fixture
def api_client() -> Iterator[TestClient]:
    """A test client bound to a freshly built application."""
    with TestClient(create_application()) as client:
        yield client
