"""Health use case."""

from app.core.errors import ApplicationError, ErrorCode
from app.repositories.health_repository import HealthRepository
from app.schemas.health import HealthResponse

APPLICATION_VERSION = "0.1.0"


class HealthService:
    """Reports liveness and database connectivity."""

    def __init__(self, health_repository: HealthRepository) -> None:
        self._health_repository = health_repository

    def get_health(self) -> HealthResponse:
        """Return health, or raise a 503 ApplicationError if the database is unreachable."""
        if not self._health_repository.is_database_reachable():
            raise ApplicationError(503, ErrorCode.SERVICE_UNAVAILABLE, "Database unreachable")
        return HealthResponse(status="ok", database="reachable", version=APPLICATION_VERSION)
