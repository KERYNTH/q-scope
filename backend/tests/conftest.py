"""Shared test fixtures."""

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

# Must be set before the application module is imported.
os.environ.setdefault("QSCOPE_ENVIRONMENT", "test")

from app.main import create_application


@pytest.fixture
def api_client() -> Iterator[TestClient]:
    """A test client bound to a freshly built application."""
    with TestClient(create_application()) as client:
        yield client
