"""Password hashing (argon2id) and signed access tokens (JWT, HS256).

This module knows nothing about the database or HTTP; it only converts between plain
credentials, hashes and tokens.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cache

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import Settings

JWT_ALGORITHM = "HS256"
REQUIRED_TOKEN_CLAIMS = ("sub", "exp", "iat", "iss", "aud")

_password_hasher = PasswordHasher()


# ---- passwords -------------------------------------------------------------------------------


def hash_password(plain_password: str) -> str:
    """Return a salted argon2id hash (library defaults; parameter review tracked as U10)."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """True only when `plain_password` matches `stored_hash`. Never raises for bad input."""
    try:
        return _password_hasher.verify(stored_hash, plain_password)
    except (VerificationError, InvalidHashError):
        return False


def password_hash_needs_upgrade(stored_hash: str) -> bool:
    """True when the hash was made with weaker parameters than the current defaults."""
    return _password_hasher.check_needs_rehash(stored_hash)


@cache
def get_unknown_user_placeholder_hash() -> str:
    """A hash of a random value, verified against when the email is unknown.

    Doing the same amount of hashing work for unknown and known emails keeps response times
    from revealing which emails have accounts.
    """
    return hash_password(uuid.uuid4().hex)


# ---- access tokens ---------------------------------------------------------------------------


class InvalidAccessTokenError(Exception):
    """The token is malformed, forged, for another audience/issuer, or lacks required claims."""


class ExpiredAccessTokenError(InvalidAccessTokenError):
    """The token was valid but its lifetime has ended."""


@dataclass(frozen=True)
class IssuedAccessToken:
    token: str
    expires_in_seconds: int


def create_access_token(
    user_id: uuid.UUID, settings: Settings, *, issued_at: datetime | None = None
) -> IssuedAccessToken:
    """Sign a short-lived token that identifies the user. The role is NOT stored in the token."""
    issued_at = issued_at or datetime.now(UTC)
    lifetime = timedelta(minutes=settings.access_token_lifetime_minutes)
    claims = {
        "sub": str(user_id),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": issued_at,
        "exp": issued_at + lifetime,
    }
    token = jwt.encode(claims, settings.jwt_signing_key, algorithm=JWT_ALGORITHM)
    return IssuedAccessToken(token=token, expires_in_seconds=int(lifetime.total_seconds()))


def read_user_id_from_access_token(token: str, settings: Settings) -> uuid.UUID:
    """Validate signature, expiry, issuer, audience and required claims; return the user id."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_signing_key,
            algorithms=[JWT_ALGORITHM],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": list(REQUIRED_TOKEN_CLAIMS)},
        )
        return uuid.UUID(claims["sub"])
    except jwt.ExpiredSignatureError as error:
        raise ExpiredAccessTokenError from error
    except (jwt.InvalidTokenError, ValueError) as error:
        raise InvalidAccessTokenError from error
