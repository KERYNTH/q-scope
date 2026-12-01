"""Login and access-token authentication."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ApplicationError, ErrorCode
from app.core.security import (
    ExpiredAccessTokenError,
    InvalidAccessTokenError,
    create_access_token,
    get_unknown_user_placeholder_hash,
    hash_password,
    password_hash_needs_upgrade,
    read_user_id_from_access_token,
    verify_password,
)
from app.repositories.audit_log_repository import (
    ATTEMPTED_EMAIL_DETAIL_KEY,
    LOGIN_ACTION,
    AuditLogRepository,
)
from app.repositories.user_repository import UserRepository
from app.services.audit_service import (
    MAXIMUM_ATTEMPTED_EMAIL_LENGTH,
    AuditService,
    normalize_ip_address,
)

BEARER_CHALLENGE_HEADERS = {"WWW-Authenticate": "Bearer"}
GENERIC_LOGIN_FAILURE_TITLE = "Invalid email or password"


@dataclass(frozen=True)
class AuthenticatedUser:
    """The caller as seen by authorisation checks. Always loaded fresh from the database."""

    user_id: uuid.UUID
    email: str
    role: str


@dataclass(frozen=True)
class LoginResult:
    access_token: str
    expires_in_seconds: int


class AuthenticationService:
    def __init__(
        self,
        database_session: Session,
        user_repository: UserRepository,
        audit_log_repository: AuditLogRepository,
        audit_service: AuditService,
        settings: Settings,
    ) -> None:
        self._database_session = database_session
        self._user_repository = user_repository
        self._audit_log_repository = audit_log_repository
        self._audit_service = audit_service
        self._settings = settings

    # ---- login -------------------------------------------------------------------------------

    def login(self, email: str, password: str, ip_address: str | None) -> LoginResult:
        """Verify credentials and issue a token, or raise 401 (generic) / 429 (throttled).

        Every outcome is written to the audit log and committed, including failures.
        """
        normalized_email = email.strip().lower()[:MAXIMUM_ATTEMPTED_EMAIL_LENGTH]
        self._reject_if_throttled(normalized_email, ip_address)

        user = self._user_repository.find_by_email(normalized_email)
        # Always verify against *some* hash so unknown emails cost the same time as known ones.
        hash_to_check = user.password_hash if user else get_unknown_user_placeholder_hash()
        password_is_correct = verify_password(password, hash_to_check)

        if user is None or not user.is_active or not password_is_correct:
            self._audit_service.record(
                action=LOGIN_ACTION,
                outcome="failure",
                actor_user_id=user.user_id if user else None,
                ip_address=ip_address,
                details={ATTEMPTED_EMAIL_DETAIL_KEY: normalized_email},
            )
            self._database_session.commit()
            raise ApplicationError(
                401,
                ErrorCode.AUTHENTICATION_FAILED,
                GENERIC_LOGIN_FAILURE_TITLE,
                headers=BEARER_CHALLENGE_HEADERS,
            )

        if password_hash_needs_upgrade(user.password_hash):
            user.password_hash = hash_password(password)
        self._audit_service.record(
            action=LOGIN_ACTION,
            outcome="success",
            actor_user_id=user.user_id,
            ip_address=ip_address,
            details={ATTEMPTED_EMAIL_DETAIL_KEY: normalized_email},
        )
        self._database_session.commit()
        issued = create_access_token(user.user_id, self._settings)
        return LoginResult(issued.token, issued.expires_in_seconds)

    def _reject_if_throttled(self, normalized_email: str, ip_address: str | None) -> None:
        window_start = datetime.now(UTC) - timedelta(
            minutes=self._settings.login_failure_window_minutes
        )
        failures_for_email = self._audit_log_repository.count_failed_logins_for_email(
            normalized_email, window_start
        )
        failures_for_ip_address = 0
        valid_ip_address = normalize_ip_address(ip_address)
        if valid_ip_address:
            failures_for_ip_address = self._audit_log_repository.count_failed_logins_for_ip_address(
                valid_ip_address, window_start
            )
        email_limit_reached = failures_for_email >= self._settings.login_failure_limit_per_email
        ip_limit_reached = (
            failures_for_ip_address >= self._settings.login_failure_limit_per_ip_address
        )
        if not (email_limit_reached or ip_limit_reached):
            return
        self._audit_service.record(
            action=LOGIN_ACTION,
            outcome="denied",
            ip_address=ip_address,
            details={ATTEMPTED_EMAIL_DETAIL_KEY: normalized_email, "reason": "rate_limited"},
        )
        self._database_session.commit()
        raise ApplicationError(
            429,
            ErrorCode.RATE_LIMITED,
            "Too many failed login attempts",
            detail="Try again later.",
            headers={"Retry-After": str(self._settings.login_failure_window_minutes * 60)},
        )

    # ---- token authentication ----------------------------------------------------------------

    def authenticate_access_token(self, token: str) -> AuthenticatedUser:
        """Resolve a bearer token to an active user, or raise 401.

        The user and role are read from the database on every call, so deactivating a user or
        changing their role takes effect immediately instead of when the token expires.
        """
        try:
            user_id = read_user_id_from_access_token(token, self._settings)
        except ExpiredAccessTokenError:
            raise _unauthenticated(ErrorCode.TOKEN_EXPIRED, "Access token has expired") from None
        except InvalidAccessTokenError:
            raise _unauthenticated(
                ErrorCode.AUTHENTICATION_FAILED, "Invalid access token"
            ) from None

        user = self._user_repository.find_by_id(user_id)
        if user is None or not user.is_active:
            raise _unauthenticated(ErrorCode.AUTHENTICATION_FAILED, "Invalid access token")
        return AuthenticatedUser(user_id=user.user_id, email=user.email, role=user.role)


def missing_credentials_error() -> ApplicationError:
    return _unauthenticated(ErrorCode.AUTHENTICATION_FAILED, "Authentication required")


def _unauthenticated(error_code: ErrorCode, title: str) -> ApplicationError:
    return ApplicationError(401, error_code, title, headers=BEARER_CHALLENGE_HEADERS)
