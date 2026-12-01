"""Deny by default: every route requires authentication unless it is explicitly public."""

import uuid
from typing import Annotated

import pytest
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import require_role
from app.main import create_application
from app.models import AuditLog
from app.services.authentication_service import AuthenticatedUser
from tests.factories import create_user_with_password
from tests.integration.test_current_user import bearer, token_for

PUBLIC_ROUTES = {("GET", "/api/v1/health"), ("POST", "/api/v1/auth/login")}
IGNORED_METHODS = {"HEAD", "OPTIONS"}


def all_api_routes() -> list[tuple[str, str]]:
    """(METHOD, path template) for every API operation, read from the generated OpenAPI schema.

    The schema is used instead of `application.routes` because included routers are resolved
    lazily and are not visible there.
    """
    paths = create_application().openapi()["paths"]
    routes = [
        (method.upper(), path)
        for path, path_item in paths.items()
        if path.startswith("/api/")
        for method in path_item
        if method.upper() not in IGNORED_METHODS
    ]
    return sorted(routes)


def concrete_path(path_template: str) -> str:
    """Fill every {parameter} with a random UUID so the route can be requested."""
    parts = []
    for part in path_template.split("/"):
        parts.append(str(uuid.uuid4()) if part.startswith("{") else part)
    return "/".join(parts)


@pytest.mark.parametrize(
    ("method", "path"), [route for route in all_api_routes() if route not in PUBLIC_ROUTES]
)
def test_every_non_public_route_rejects_requests_without_a_token(
    api_client: TestClient, method: str, path: str
) -> None:
    response = api_client.request(method, concrete_path(path))
    assert response.status_code == 401, f"{method} {path} is reachable without authentication"
    assert response.json()["error_code"] == "AUTHENTICATION_FAILED"


def test_the_route_list_is_not_empty_and_public_routes_exist() -> None:
    existing = set(all_api_routes())
    assert len(existing) >= 3, "route discovery found (almost) nothing; the walk would be vacuous"
    assert existing >= PUBLIC_ROUTES, "PUBLIC_ROUTES names routes that do not exist"


# ---- role checks (the building block every later endpoint uses) ------------------------------


def application_with_admin_only_route() -> TestClient:
    application = create_application()
    router = APIRouter()

    @router.get("/api/v1/_test/admin-only")
    def admin_only(
        user: Annotated[AuthenticatedUser, Depends(require_role("admin"))],
    ) -> dict[str, str]:
        return {"role": user.role}

    @router.get("/api/v1/_test/staff")
    def staff(
        user: Annotated[AuthenticatedUser, Depends(require_role("admin", "researcher"))],
    ) -> dict[str, str]:
        return {"role": user.role}

    application.include_router(router)
    return TestClient(application)


@pytest.mark.parametrize(
    ("role", "path", "expected_status"),
    [
        ("admin", "/api/v1/_test/admin-only", 200),
        ("researcher", "/api/v1/_test/admin-only", 403),
        ("viewer", "/api/v1/_test/admin-only", 403),
        ("admin", "/api/v1/_test/staff", 200),
        ("researcher", "/api/v1/_test/staff", 200),
        ("viewer", "/api/v1/_test/staff", 403),
    ],
)
def test_role_matrix(database_session: Session, role: str, path: str, expected_status: int) -> None:
    client = application_with_admin_only_route()
    user, _ = create_user_with_password(database_session, role=role)
    response = client.get(path, headers=bearer(token_for(user.user_id)))
    assert response.status_code == expected_status
    if expected_status == 403:
        assert response.json()["error_code"] == "PERMISSION_DENIED"


def test_role_check_without_a_token_is_401_not_403() -> None:
    response = application_with_admin_only_route().get("/api/v1/_test/admin-only")
    assert response.status_code == 401


def test_denied_access_is_audited_with_actor_and_required_roles(database_session: Session) -> None:
    client = application_with_admin_only_route()
    user, _ = create_user_with_password(database_session, role="viewer")
    client.get("/api/v1/_test/admin-only", headers=bearer(token_for(user.user_id)))

    database_session.expire_all()
    (event,) = database_session.scalars(
        select(AuditLog).where(AuditLog.action == "authorization.check")
    )
    assert (event.outcome, event.actor_user_id) == ("denied", user.user_id)
    assert event.details == {"required_roles": ["admin"], "actor_role": "viewer"}
