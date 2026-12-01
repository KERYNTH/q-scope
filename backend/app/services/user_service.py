"""Creating users (used by the command-line tool; there is no public sign-up in v0.1)."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import User
from app.models.user import USER_ROLES
from app.repositories.user_repository import UserRepository
from app.services.audit_service import AuditService

MINIMUM_PASSWORD_LENGTH = 12
MAXIMUM_PASSWORD_LENGTH = 1024
MAXIMUM_EMAIL_LENGTH = 320


class UserCreationError(Exception):
    """The requested user cannot be created; the message is safe to show to the operator."""


class UserService:
    def __init__(
        self,
        database_session: Session,
        user_repository: UserRepository,
        audit_service: AuditService,
    ) -> None:
        self._database_session = database_session
        self._user_repository = user_repository
        self._audit_service = audit_service

    def create_user(self, *, email: str, password: str, role: str) -> User:
        """Validate, hash the password with argon2id, store the user and audit the creation."""
        normalized_email = _validate_email(email)
        if role not in USER_ROLES:
            raise UserCreationError(f"role must be one of: {', '.join(USER_ROLES)}")
        _validate_password(password)

        if self._user_repository.find_by_email(normalized_email) is not None:
            raise UserCreationError("a user with this email already exists")
        try:
            user = self._user_repository.add(
                email=normalized_email, password_hash=hash_password(password), role=role
            )
        except IntegrityError:  # lost a race with a concurrent creation
            self._database_session.rollback()
            raise UserCreationError("a user with this email already exists") from None

        self._audit_service.record(
            action="user.create",
            outcome="success",
            resource_type="user",
            resource_id=str(user.user_id),
            details={"role": role},
        )
        self._database_session.commit()
        return user


def _validate_email(email: str) -> str:
    normalized_email = email.strip().lower()
    local_part, separator, domain = normalized_email.partition("@")
    if not separator or not local_part or "." not in domain or " " in normalized_email:
        raise UserCreationError("email address is not valid")
    if len(normalized_email) > MAXIMUM_EMAIL_LENGTH:
        raise UserCreationError(f"email must be at most {MAXIMUM_EMAIL_LENGTH} characters")
    return normalized_email


def _validate_password(password: str) -> None:
    if len(password) < MINIMUM_PASSWORD_LENGTH:
        raise UserCreationError(f"password must be at least {MINIMUM_PASSWORD_LENGTH} characters")
    if len(password) > MAXIMUM_PASSWORD_LENGTH:
        raise UserCreationError(f"password must be at most {MAXIMUM_PASSWORD_LENGTH} characters")
