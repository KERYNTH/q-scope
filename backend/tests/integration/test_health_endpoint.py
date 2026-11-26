import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def test_health_reports_database_reachable(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "reachable", "version": "0.1.0"}


def test_unknown_path_returns_problem_json(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["error_code"] == "RESOURCE_NOT_FOUND"
