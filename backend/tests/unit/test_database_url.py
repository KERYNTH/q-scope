import secrets

from pydantic import SecretStr
from sqlalchemy.engine import make_url

from app.core.config import Settings


def test_url_without_password_has_no_credentials_separator() -> None:
    settings = Settings(
        _env_file=None, database_host="db.internal", database_user="reader", database_name="main"
    )
    assert settings.database_url == "postgresql+psycopg://reader@db.internal:5432/main"


def test_password_survives_special_characters_round_trip() -> None:
    generated_password = secrets.token_urlsafe(16) + "@/:%"
    settings = Settings(_env_file=None, database_password=SecretStr(generated_password))
    assert make_url(settings.database_url).password == generated_password


def test_password_is_not_exposed_in_repr() -> None:
    generated_password = secrets.token_urlsafe(16)
    settings = Settings(_env_file=None, database_password=SecretStr(generated_password))
    assert generated_password not in repr(settings)
