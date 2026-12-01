"""GET /auth/me and bearer-token handling."""

import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_access_token
from tests.factories import create_user_with_password

ME_URL = "/api/v1/auth/me"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def token_for(user_id: uuid.UUID, **kwargs: datetime) -> str:
    return create_access_token(user_id, get_settings(), **kwargs).token


def test_valid_token_returns_the_user(api_client: TestClient, database_session: Session) -> None:
    user, _ = create_user_with_password(database_session, role="viewer")
    response = api_client.get(ME_URL, headers=bearer(token_for(user.user_id)))
    assert response.status_code == 200
    assert response.json() == {"user_id": str(user.user_id), "email": user.email, "role": "viewer"}
    assert "password" not in response.text


def test_missing_authorization_header_is_401_with_bearer_challenge(api_client: TestClient) -> None:
    response = api_client.get(ME_URL)
    assert response.status_code == 401
    assert response.json()["error_code"] == "AUTHENTICATION_FAILED"
    assert response.headers["www-authenticate"] == "Bearer"


def test_non_bearer_scheme_is_401(api_client: TestClient) -> None:
    response = api_client.get(ME_URL, headers={"Authorization": "Basic dXNlcjpwYXNz"})
    assert response.status_code == 401


def test_garbage_token_is_401(api_client: TestClient) -> None:
    assert api_client.get(ME_URL, headers=bearer("not.a.token")).status_code == 401


def test_expired_token_is_401_with_token_expired_code(
    api_client: TestClient, database_session: Session
) -> None:
    user, _ = create_user_with_password(database_session)
    expired = token_for(user.user_id, issued_at=datetime.now(UTC) - timedelta(hours=1))
    response = api_client.get(ME_URL, headers=bearer(expired))
    assert response.status_code == 401
    assert response.json()["error_code"] == "TOKEN_EXPIRED"


def test_token_signed_with_a_different_key_is_401(
    api_client: TestClient, database_session: Session
) -> None:
    user, _ = create_user_with_password(database_session)
    now = datetime.now(UTC)
    forged = jwt.encode(
        {
            "sub": str(user.user_id),
            "iss": get_settings().jwt_issuer,
            "aud": get_settings().jwt_audience,
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        secrets.token_urlsafe(48),
        algorithm="HS256",
    )
    assert api_client.get(ME_URL, headers=bearer(forged)).status_code == 401


def test_token_for_a_user_that_does_not_exist_is_401(api_client: TestClient) -> None:
    assert api_client.get(ME_URL, headers=bearer(token_for(uuid.uuid4()))).status_code == 401


def test_deactivating_a_user_invalidates_existing_tokens_immediately(
    api_client: TestClient, database_session: Session
) -> None:
    user, _ = create_user_with_password(database_session)
    token = token_for(user.user_id)
    assert api_client.get(ME_URL, headers=bearer(token)).status_code == 200

    user.is_active = False
    database_session.commit()

    assert api_client.get(ME_URL, headers=bearer(token)).status_code == 401


def test_role_changes_apply_immediately_because_role_is_not_in_the_token(
    api_client: TestClient, database_session: Session
) -> None:
    user, _ = create_user_with_password(database_session, role="admin")
    token = token_for(user.user_id)
    assert api_client.get(ME_URL, headers=bearer(token)).json()["role"] == "admin"

    user.role = "viewer"
    database_session.commit()

    assert api_client.get(ME_URL, headers=bearer(token)).json()["role"] == "viewer"
