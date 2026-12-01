"""POST /auth/login: success, indistinguishable failures, throttling, auditing, no leaks."""

import logging
import secrets
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import password_hash_needs_upgrade
from app.models import AuditLog, User
from app.repositories.audit_log_repository import AuditLogRepository
from app.repositories.user_repository import UserRepository
from app.services.audit_service import AuditService
from app.services.authentication_service import AuthenticationService
from tests.factories import create_audit_log, create_user_with_password

LOGIN_URL = "/api/v1/auth/login"


def attempt_login(client: TestClient, email: str, password: str) -> object:
    return client.post(LOGIN_URL, json={"email": email, "password": password})


def audit_events(session: Session, action: str = "user.login") -> list[AuditLog]:
    session.expire_all()
    statement = select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.created_at)
    return list(session.scalars(statement))


# ---- success ---------------------------------------------------------------------------------


def test_correct_credentials_return_a_signed_short_lived_token(
    api_client: TestClient, database_session: Session
) -> None:
    user, password = create_user_with_password(database_session)
    response = api_client.post(LOGIN_URL, json={"email": user.email, "password": password})

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in_seconds"] == get_settings().access_token_lifetime_minutes * 60
    settings = get_settings()
    claims = jwt.decode(
        body["access_token"],
        settings.jwt_signing_key,
        algorithms=["HS256"],
        audience=settings.jwt_audience,
        issuer=settings.jwt_issuer,
    )
    assert claims["sub"] == str(user.user_id)


def test_successful_login_is_audited_with_the_actor(
    api_client: TestClient, database_session: Session
) -> None:
    user, password = create_user_with_password(database_session)
    attempt_login(api_client, user.email, password)
    (event,) = audit_events(database_session)
    assert (event.outcome, event.actor_user_id) == ("success", user.user_id)


def test_email_is_matched_ignoring_case_and_surrounding_spaces(
    api_client: TestClient, database_session: Session
) -> None:
    user, password = create_user_with_password(database_session)
    response = attempt_login(api_client, f"  {user.email.upper()}  ", password)
    assert response.status_code == 200  # type: ignore[attr-defined]


def test_older_password_hash_is_upgraded_on_successful_login(
    api_client: TestClient, database_session: Session
) -> None:
    user, password = create_user_with_password(database_session)
    user.password_hash = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash(password)
    database_session.commit()

    attempt_login(api_client, user.email, password)

    database_session.expire_all()
    refreshed = database_session.get(User, user.user_id)
    assert refreshed is not None
    assert not password_hash_needs_upgrade(refreshed.password_hash)


# ---- failures look identical -----------------------------------------------------------------


def test_wrong_password_unknown_email_and_inactive_user_get_identical_responses(
    api_client: TestClient, database_session: Session
) -> None:
    active_user, password = create_user_with_password(database_session)
    inactive_user, inactive_password = create_user_with_password(database_session, is_active=False)

    wrong_password = attempt_login(api_client, active_user.email, secrets.token_urlsafe(12))
    unknown_email = attempt_login(api_client, "nobody@example.com", password)
    inactive = attempt_login(api_client, inactive_user.email, inactive_password)

    responses = [wrong_password, unknown_email, inactive]
    assert {r.status_code for r in responses} == {401}  # type: ignore[attr-defined]
    assert len({r.text for r in responses}) == 1  # type: ignore[attr-defined]
    assert wrong_password.json()["error_code"] == "AUTHENTICATION_FAILED"  # type: ignore[attr-defined]
    assert wrong_password.headers["www-authenticate"] == "Bearer"  # type: ignore[attr-defined]


def test_failed_login_is_audited_without_the_password(
    api_client: TestClient, database_session: Session
) -> None:
    user, _ = create_user_with_password(database_session)
    wrong_password = secrets.token_urlsafe(12)
    attempt_login(api_client, user.email.upper(), wrong_password)

    (event,) = audit_events(database_session)
    assert event.outcome == "failure"
    assert event.actor_user_id == user.user_id
    assert event.details == {"attempted_email": user.email}
    assert wrong_password not in str(event.details)


def test_failed_login_for_unknown_email_is_audited_without_an_actor(
    api_client: TestClient, database_session: Session
) -> None:
    attempt_login(api_client, "Nobody@Example.com", secrets.token_urlsafe(12))
    (event,) = audit_events(database_session)
    assert (event.outcome, event.actor_user_id) == ("failure", None)
    assert event.details == {"attempted_email": "nobody@example.com"}


# ---- throttling ------------------------------------------------------------------------------


def test_sixth_attempt_for_the_same_email_is_throttled_even_with_the_right_password(
    api_client: TestClient, database_session: Session
) -> None:
    user, password = create_user_with_password(database_session)
    for _ in range(5):
        assert attempt_login(api_client, user.email, secrets.token_urlsafe(12)).status_code == 401  # type: ignore[attr-defined]

    throttled = attempt_login(api_client, user.email, password)

    assert throttled.status_code == 429  # type: ignore[attr-defined]
    assert throttled.json()["error_code"] == "RATE_LIMITED"  # type: ignore[attr-defined]
    assert int(throttled.headers["retry-after"]) > 0  # type: ignore[attr-defined]
    denied = [e for e in audit_events(database_session) if e.outcome == "denied"]
    assert len(denied) == 1
    assert denied[0].details is not None and denied[0].details["reason"] == "rate_limited"


def test_throttling_is_per_email_so_other_accounts_are_unaffected(
    api_client: TestClient, database_session: Session
) -> None:
    victim, _ = create_user_with_password(database_session)
    other, other_password = create_user_with_password(database_session)
    for _ in range(5):
        attempt_login(api_client, victim.email, secrets.token_urlsafe(12))
    assert attempt_login(api_client, other.email, other_password).status_code == 200  # type: ignore[attr-defined]


def test_failures_older_than_the_window_do_not_count(
    api_client: TestClient, database_session: Session
) -> None:
    user, password = create_user_with_password(database_session)
    long_ago = datetime.now(UTC) - timedelta(
        minutes=get_settings().login_failure_window_minutes + 1
    )
    for _ in range(5):
        create_audit_log(
            database_session,
            action="user.login",
            outcome="failure",
            details={"attempted_email": user.email},
            created_at=long_ago,
        )
    database_session.commit()
    assert attempt_login(api_client, user.email, password).status_code == 200  # type: ignore[attr-defined]


def test_throttling_also_applies_per_ip_address(database_session: Session) -> None:
    settings = get_settings()
    shared_address = "203.0.113.9"
    for index in range(settings.login_failure_limit_per_ip_address):
        create_audit_log(
            database_session,
            action="user.login",
            outcome="failure",
            ip_address=shared_address,
            details={"attempted_email": f"person{index}@example.com"},
        )
    database_session.commit()
    user, password = create_user_with_password(database_session)
    audit_log_repository = AuditLogRepository(database_session)
    service = AuthenticationService(
        database_session,
        UserRepository(database_session),
        audit_log_repository,
        AuditService(audit_log_repository),
        settings,
    )

    from app.core.errors import ApplicationError

    with pytest.raises(ApplicationError) as raised:
        service.login(user.email, password, ip_address=shared_address)
    assert raised.value.status_code == 429
    assert service.login(user.email, password, ip_address="203.0.113.10").access_token


# ---- input validation and leaks --------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {"email": "a@example.com"},
        {"password": "x"},
        {"email": "a@example.com", "password": ""},
        {"email": "a@example.com", "password": "x" * 1025},
        {"email": "a@example.com", "password": "x", "role": "admin"},
        {"email": "a@example.com", "password": 123},
    ],
)
def test_malformed_login_requests_are_rejected_with_422(
    api_client: TestClient, body: dict[str, object]
) -> None:
    response = api_client.post(LOGIN_URL, json=body)
    assert response.status_code == 422
    assert response.json()["error_code"] == "VALIDATION_FAILED"


def test_validation_errors_do_not_echo_the_submitted_password(api_client: TestClient) -> None:
    secret_value = secrets.token_urlsafe(16)
    response = api_client.post(
        LOGIN_URL, json={"email": "a@example.com", "password": secret_value, "extra": 1}
    )
    assert response.status_code == 422
    assert secret_value not in response.text


def test_password_and_token_never_appear_in_logs_or_responses(
    api_client: TestClient, database_session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    user, password = create_user_with_password(database_session)
    wrong_password = secrets.token_urlsafe(12)
    with caplog.at_level(logging.DEBUG):
        failure = attempt_login(api_client, user.email, wrong_password)
        success = attempt_login(api_client, user.email, password)

    token = success.json()["access_token"]  # type: ignore[attr-defined]
    for forbidden in (password, wrong_password, token, user.password_hash):
        assert forbidden not in caplog.text
    assert user.password_hash not in success.text  # type: ignore[attr-defined]
    assert wrong_password not in failure.text  # type: ignore[attr-defined]
