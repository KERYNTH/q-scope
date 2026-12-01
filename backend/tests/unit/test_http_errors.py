from fastapi.testclient import TestClient


def test_unsupported_method_returns_problem_json_with_allow_header(api_client: TestClient) -> None:
    response = api_client.post("/api/v1/health")
    assert response.status_code == 405
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["error_code"] == "METHOD_NOT_ALLOWED"
    assert "GET" in response.headers["allow"]


def test_request_body_validation_errors_list_the_invalid_fields(api_client: TestClient) -> None:
    response = api_client.post("/api/v1/auth/login", json={"email": "someone@example.com"})
    assert response.status_code == 422
    body = response.json()
    assert body["error_code"] == "VALIDATION_FAILED"
    assert any(field["field_name"].endswith("password") for field in body["invalid_fields"])
