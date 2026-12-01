"""Application configuration, read from environment variables (never committed)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

INSECURE_PLACEHOLDER_SIGNING_KEY = "change-me-in-development-only-not-a-real-secret"
MINIMUM_PRODUCTION_SIGNING_KEY_LENGTH = 32


class Settings(BaseSettings):
    """Typed settings. Environment variables use the QSCOPE_ prefix."""

    model_config = SettingsConfigDict(
        env_prefix="QSCOPE_",
        env_file=("../.env", ".env"),
        extra="ignore",
        populate_by_name=True,
    )

    environment: Literal["development", "test", "production"] = "development"
    # The connection URL is assembled from parts so no credentials appear in any URL string.
    database_host: str = "localhost"
    database_port: int = 5432
    database_name: str = "qscope"
    database_user: str = "qscope"
    # Same variable name as the Postgres image, so one .env entry serves database and app.
    database_password: SecretStr | None = Field(default=None, validation_alias="POSTGRES_PASSWORD")
    jwt_signing_key: str = INSECURE_PLACEHOLDER_SIGNING_KEY
    jwt_issuer: str = "q-scope"
    jwt_audience: str = "q-scope-api"
    access_token_lifetime_minutes: int = Field(default=15, ge=1, le=120)
    # Failed-login throttling (counted from the audit log).
    login_failure_limit_per_email: int = Field(default=5, ge=1)
    login_failure_limit_per_ip_address: int = Field(default=20, ge=1)
    login_failure_window_minutes: int = Field(default=15, ge=1)
    allowed_frontend_origin: str = "http://localhost:5173"
    # Uploaded files live here, outside any web-served path. In Docker this is a named volume.
    storage_root: Path = Path("storage")
    max_upload_bytes: int = Field(default=50 * 1024 * 1024, ge=1)
    max_json_request_bytes: int = Field(default=1024 * 1024, ge=1)
    # Import limits and worker behaviour.
    max_import_rows: int = Field(default=1_000_000, ge=1)
    max_stored_validation_errors: int = Field(default=10_000, ge=1)
    import_batch_size: int = Field(default=5_000, ge=1)
    # Graph queries that run algorithms in memory refuse to load more transactions than this.
    max_edges_loaded_for_analysis: int = Field(default=200_000, ge=1)
    worker_poll_interval_seconds: float = Field(default=2.0, gt=0)
    stale_job_timeout_minutes: int = Field(default=15, ge=1)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @property
    def database_url(self) -> str:
        """SQLAlchemy URL built from the individual database settings."""
        password = self.database_password.get_secret_value() if self.database_password else None
        return URL.create(
            "postgresql+psycopg",
            username=self.database_user,
            password=password,
            host=self.database_host,
            port=self.database_port,
            database=self.database_name,
        ).render_as_string(hide_password=False)

    @model_validator(mode="after")
    def refuse_placeholder_signing_key_in_production(self) -> "Settings":
        if self.environment != "production":
            return self
        if self.jwt_signing_key == INSECURE_PLACEHOLDER_SIGNING_KEY:
            raise ValueError("QSCOPE_JWT_SIGNING_KEY must be set explicitly in production")
        if len(self.jwt_signing_key) < MINIMUM_PRODUCTION_SIGNING_KEY_LENGTH:
            raise ValueError(
                f"QSCOPE_JWT_SIGNING_KEY must be at least {MINIMUM_PRODUCTION_SIGNING_KEY_LENGTH}"
                " characters in production"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings instance (cached; overridable in tests)."""
    return Settings()
