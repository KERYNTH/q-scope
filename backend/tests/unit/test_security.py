import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from argon2 import PasswordHasher

from app.core.config import Settings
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


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {"jwt_signing_key": secrets.token_urlsafe(48)}
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


# ---- passwords -------------------------------------------------------------------------------


def test_hash_verifies_only_the_original_password() -> None:
    original = secrets.token_urlsafe(16)
    stored_hash = hash_password(original)
    assert verify_password(original, stored_hash)
    assert not verify_password(original + "x", stored_hash)


def test_hash_is_argon2id_and_never_contains_the_password() -> None:
    original = secrets.token_urlsafe(16)
    stored_hash = hash_password(original)
    assert stored_hash.startswith("$argon2id$")
    assert original not in stored_hash


def test_same_password_hashes_differently_because_of_random_salt() -> None:
    original = secrets.token_urlsafe(16)
    assert hash_password(original) != hash_password(original)


@pytest.mark.parametrize("garbage", ["", "not-a-hash", "$argon2id$broken"])
def test_verifying_against_a_malformed_hash_is_false_not_an_error(garbage: str) -> None:
    assert verify_password("anything", garbage) is False


def test_weaker_hash_is_flagged_for_upgrade_and_current_hash_is_not() -> None:
    original = secrets.token_urlsafe(16)
    weak_hash = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash(original)
    assert password_hash_needs_upgrade(weak_hash)
    assert not password_hash_needs_upgrade(hash_password(original))


def test_placeholder_hash_for_unknown_users_is_stable_and_valid() -> None:
    assert get_unknown_user_placeholder_hash() == get_unknown_user_placeholder_hash()
    assert get_unknown_user_placeholder_hash().startswith("$argon2id$")


# ---- tokens ----------------------------------------------------------------------------------


def test_token_round_trip_returns_the_user_id() -> None:
    settings, user_id = make_settings(), uuid.uuid4()
    issued = create_access_token(user_id, settings)
    assert issued.expires_in_seconds == settings.access_token_lifetime_minutes * 60
    assert read_user_id_from_access_token(issued.token, settings) == user_id


def test_token_contains_no_role_or_email() -> None:
    settings = make_settings()
    token = create_access_token(uuid.uuid4(), settings).token
    claims = jwt.decode(token, options={"verify_signature": False})
    assert set(claims) == {"sub", "iss", "aud", "iat", "exp"}


def test_expired_token_is_reported_as_expired() -> None:
    settings = make_settings()
    long_ago = datetime.now(UTC) - timedelta(hours=2)
    token = create_access_token(uuid.uuid4(), settings, issued_at=long_ago).token
    with pytest.raises(ExpiredAccessTokenError):
        read_user_id_from_access_token(token, settings)


def test_token_signed_with_another_key_is_rejected() -> None:
    token = create_access_token(uuid.uuid4(), make_settings()).token
    with pytest.raises(InvalidAccessTokenError):
        read_user_id_from_access_token(token, make_settings())


def test_tampered_token_is_rejected() -> None:
    settings = make_settings()
    token = create_access_token(uuid.uuid4(), settings).token
    header, payload, signature = token.split(".")
    tampered_signature = ("A" if signature[0] != "A" else "B") + signature[1:]
    with pytest.raises(InvalidAccessTokenError):
        read_user_id_from_access_token(f"{header}.{payload}.{tampered_signature}", settings)


@pytest.mark.parametrize(
    "override", [{"jwt_audience": "someone-else"}, {"jwt_issuer": "someone-else"}]
)
def test_token_for_another_audience_or_issuer_is_rejected(override: dict[str, str]) -> None:
    key = secrets.token_urlsafe(48)
    token = create_access_token(uuid.uuid4(), make_settings(jwt_signing_key=key, **override)).token
    with pytest.raises(InvalidAccessTokenError):
        read_user_id_from_access_token(token, make_settings(jwt_signing_key=key))


def test_unsigned_token_with_alg_none_is_rejected() -> None:
    settings = make_settings()
    now = datetime.now(UTC)
    unsigned = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        key=None,
        algorithm="none",
    )
    with pytest.raises(InvalidAccessTokenError):
        read_user_id_from_access_token(unsigned, settings)


def test_token_missing_a_required_claim_is_rejected() -> None:
    settings = make_settings()
    incomplete = jwt.encode(
        {"sub": str(uuid.uuid4()), "iss": settings.jwt_issuer, "aud": settings.jwt_audience},
        settings.jwt_signing_key,
        algorithm="HS256",
    )
    with pytest.raises(InvalidAccessTokenError):
        read_user_id_from_access_token(incomplete, settings)


def test_token_whose_subject_is_not_a_uuid_is_rejected() -> None:
    settings = make_settings()
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": "not-a-uuid",
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        settings.jwt_signing_key,
        algorithm="HS256",
    )
    with pytest.raises(InvalidAccessTokenError):
        read_user_id_from_access_token(token, settings)


@pytest.mark.parametrize("garbage", ["", "abc", "a.b.c", "Bearer x"])
def test_garbage_is_rejected(garbage: str) -> None:
    with pytest.raises(InvalidAccessTokenError):
        read_user_id_from_access_token(garbage, make_settings())
