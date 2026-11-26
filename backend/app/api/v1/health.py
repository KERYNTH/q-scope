"""GET /api/v1/health"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_database_session
from app.repositories.health_repository import HealthRepository
from app.schemas.health import HealthResponse
from app.services.health_service import HealthService

router = APIRouter(tags=["health"])


def get_health_service(
    database_session: Annotated[Session, Depends(get_database_session)],
) -> HealthService:
    return HealthService(HealthRepository(database_session))


@router.get("/health", response_model=HealthResponse, operation_id="get_health")
def get_health(
    health_service: Annotated[HealthService, Depends(get_health_service)],
) -> HealthResponse:
    """Liveness and database connectivity."""
    return health_service.get_health()
