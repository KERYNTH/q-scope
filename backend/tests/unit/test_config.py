import pytest
from pydantic import ValidationError

from app.core.config import INSECURE_PLACEHOLDER_SIGNING_KEY, Settings


def test_production_refuses_placeholder_signing_key() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            environment="production",
            jwt_signing_key=INSECURE_PLACEHOLDER_SIGNING_KEY,
        )


def test_production_accepts_explicit_signing_key() -> None:
    settings = Settings(_env_file=None, environment="production", jwt_signing_key="x" * 40)
    assert settings.environment == "production"


def test_development_allows_placeholder_signing_key() -> None:
    assert Settings(_env_file=None, environment="development").access_token_lifetime_minutes == 15
