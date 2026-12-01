"""Shared test fixtures."""

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from hypothesis import settings as hypothesis_settings

# Must be set before the application module is imported.
os.environ.setdefault("QSCOPE_ENVIRONMENT", "test")
# Tests always use their own database so a developer's data is never touched.
os.environ["QSCOPE_DATABASE_NAME"] = "qscope_test"

from app.main import create_application

# Property tests: a quick profile for everyday runs, a thorough one for CI and before a release.
# Choose with HYPOTHESIS_PROFILE=ci (default: dev).
hypothesis_settings.register_profile("dev", max_examples=25, deadline=None)
hypothesis_settings.register_profile("ci", max_examples=300, deadline=None)
hypothesis_settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "dev"))


@pytest.fixture
def api_client() -> Iterator[TestClient]:
    """A test client bound to a freshly built application."""
    with TestClient(create_application()) as client:
        yield client
