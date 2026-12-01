"""Creating users: service rules and the command-line tool."""

import secrets

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cli.create_user import main as create_user_command
from app.models import AuditLog, User
from app.repositories.audit_log_repository import AuditLogRepository
from app.repositories.user_repository import UserRepository
from app.services.audit_service import AuditService
from app.services.user_service import UserCreationError, UserService

PASSWORD_VARIABLE = "QSCOPE_TEST_NEW_USER_VALUE"


def make_service(session: Session) -> UserService:
    return UserService(session, UserRepository(session), AuditService(AuditLogRepository(session)))


def test_created_user_has_normalised_email_and_argon2_hash(database_session: Session) -> None:
    chosen = secrets.token_urlsafe(16)
    user = make_service(database_session).create_user(
        email="  New.Person@Example.COM ", password=chosen, role="researcher"
    )
    assert user.email == "new.person@example.com"
    assert user.password_hash.startswith("$argon2id$")
    assert chosen not in user.password_hash
    assert user.is_active is True


def test_creation_is_audited_without_credentials(database_session: Session) -> None:
    chosen = secrets.token_urlsafe(16)
    user = make_service(database_session).create_user(
        email="audited@example.com", password=chosen, role="admin"
    )
    (event,) = database_session.scalars(select(AuditLog).where(AuditLog.action == "user.create"))
    assert event.resource_id == str(user.user_id)
    assert event.details == {"role": "admin"}
    assert chosen not in str(event.details) and user.password_hash not in str(event.details)


@pytest.mark.parametrize("length", [0, 1, 11])
def test_short_passwords_are_refused(database_session: Session, length: int) -> None:
    with pytest.raises(UserCreationError, match="at least 12"):
        make_service(database_session).create_user(
            email="short@example.com", password="x" * length, role="viewer"
        )


def test_overlong_passwords_are_refused(database_session: Session) -> None:
    with pytest.raises(UserCreationError, match="at most"):
        make_service(database_session).create_user(
            email="long@example.com", password="x" * 1025, role="viewer"
        )


@pytest.mark.parametrize("email", ["", "plain", "@example.com", "a@", "a@nodot", "a b@example.com"])
def test_invalid_emails_are_refused(database_session: Session, email: str) -> None:
    with pytest.raises(UserCreationError, match="email"):
        make_service(database_session).create_user(
            email=email, password=secrets.token_urlsafe(16), role="viewer"
        )


def test_unknown_role_is_refused(database_session: Session) -> None:
    with pytest.raises(UserCreationError, match="role"):
        make_service(database_session).create_user(
            email="role@example.com", password=secrets.token_urlsafe(16), role="owner"
        )


def test_duplicate_email_is_refused_ignoring_case(database_session: Session) -> None:
    service = make_service(database_session)
    service.create_user(email="dup@example.com", password=secrets.token_urlsafe(16), role="viewer")
    with pytest.raises(UserCreationError, match="already exists"):
        service.create_user(
            email="DUP@example.com", password=secrets.token_urlsafe(16), role="viewer"
        )


# ---- command-line tool -----------------------------------------------------------------------


def test_command_creates_a_user_from_an_environment_variable(
    database_session: Session, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    chosen = secrets.token_urlsafe(16)
    monkeypatch.setenv(PASSWORD_VARIABLE, chosen)
    exit_code = create_user_command(
        ["--email", "cli@example.com", "--role", "admin", "--password-from-env", PASSWORD_VARIABLE]
    )
    assert exit_code == 0
    output = capsys.readouterr().out
    assert "cli@example.com" in output and chosen not in output
    user = database_session.scalar(select(User).where(User.email == "cli@example.com"))
    assert user is not None and user.role == "admin"


def test_command_reports_a_missing_environment_variable(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv(PASSWORD_VARIABLE, raising=False)
    exit_code = create_user_command(
        ["--email", "x@example.com", "--password-from-env", PASSWORD_VARIABLE]
    )
    assert exit_code == 1
    assert PASSWORD_VARIABLE in capsys.readouterr().err


def test_command_reports_a_weak_password_without_echoing_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(PASSWORD_VARIABLE, "short")
    exit_code = create_user_command(
        ["--email", "weak@example.com", "--password-from-env", PASSWORD_VARIABLE]
    )
    assert exit_code == 1
    assert "at least 12" in capsys.readouterr().err


def test_command_has_no_way_to_pass_the_password_as_an_argument() -> None:
    with pytest.raises(SystemExit):
        create_user_command(["--email", "a@example.com", "--password", "something"])
