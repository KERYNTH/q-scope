"""FastAPI dependencies shared by all routers: services, current user and role checks."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_database_session
from app.core.errors import ApplicationError, ErrorCode
from app.repositories.audit_log_repository import AuditLogRepository
from app.repositories.dataset_repository import DatasetRepository
from app.repositories.graph_query_repository import GraphQueryRepository
from app.repositories.graph_repository import GraphRepository
from app.repositories.import_validation_error_repository import ImportValidationErrorRepository
from app.repositories.processing_job_repository import ProcessingJobRepository
from app.repositories.user_repository import UserRepository
from app.services.audit_service import AuditService
from app.services.authentication_service import (
    AuthenticatedUser,
    AuthenticationService,
    missing_credentials_error,
)
from app.services.dataset_service import DatasetService
from app.services.graph_query_service import GraphQueryService
from app.services.processing_job_service import ProcessingJobService
from app.storage.local_file_storage import FileStorage, LocalFileStorage

# auto_error=False so a missing header becomes our problem+json 401 (not FastAPI's default 403).
bearer_scheme = HTTPBearer(auto_error=False, description="Access token from POST /auth/login")

DatabaseSession = Annotated[Session, Depends(get_database_session)]
AppSettings = Annotated[Settings, Depends(get_settings)]


def get_audit_service(database_session: DatabaseSession) -> AuditService:
    return AuditService(AuditLogRepository(database_session))


def get_authentication_service(
    database_session: DatabaseSession, settings: AppSettings
) -> AuthenticationService:
    audit_log_repository = AuditLogRepository(database_session)
    return AuthenticationService(
        database_session=database_session,
        user_repository=UserRepository(database_session),
        audit_log_repository=audit_log_repository,
        audit_service=AuditService(audit_log_repository),
        settings=settings,
    )


def get_client_ip_address(request: Request) -> str | None:
    """Address of the direct peer. Forwarded headers are deliberately NOT trusted."""
    return request.client.host if request.client else None


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    authentication_service: Annotated[AuthenticationService, Depends(get_authentication_service)],
) -> AuthenticatedUser:
    """Resolve the bearer token to an active user, or respond 401."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise missing_credentials_error()
    return authentication_service.authenticate_access_token(credentials.credentials)


CurrentUser = Annotated[AuthenticatedUser, Depends(get_current_user)]


def require_role(*allowed_roles: str) -> Callable[..., AuthenticatedUser]:
    """Dependency factory: only the listed roles may call the endpoint (deny by default)."""

    def check_role(
        current_user: CurrentUser,
        audit_service: Annotated[AuditService, Depends(get_audit_service)],
        database_session: DatabaseSession,
    ) -> AuthenticatedUser:
        if current_user.role not in allowed_roles:
            audit_service.record_permission_denied(
                actor_user_id=current_user.user_id,
                required_roles=allowed_roles,
                actor_role=current_user.role,
            )
            database_session.commit()
            raise ApplicationError(
                403, ErrorCode.PERMISSION_DENIED, "You do not have permission to do this"
            )
        return current_user

    return check_role


WriterUser = Annotated[AuthenticatedUser, Depends(require_role("admin", "researcher"))]


def get_file_storage(settings: AppSettings) -> FileStorage:
    return LocalFileStorage(settings.storage_root)


def get_dataset_service(
    database_session: DatabaseSession,
    settings: AppSettings,
    file_storage: Annotated[FileStorage, Depends(get_file_storage)],
) -> DatasetService:
    return DatasetService(
        database_session=database_session,
        dataset_repository=DatasetRepository(database_session),
        processing_job_repository=ProcessingJobRepository(database_session),
        audit_service=AuditService(AuditLogRepository(database_session)),
        file_storage=file_storage,
        settings=settings,
    )


def get_processing_job_service(database_session: DatabaseSession) -> ProcessingJobService:
    return ProcessingJobService(
        database_session=database_session,
        dataset_repository=DatasetRepository(database_session),
        processing_job_repository=ProcessingJobRepository(database_session),
        validation_error_repository=ImportValidationErrorRepository(database_session),
        audit_service=AuditService(AuditLogRepository(database_session)),
    )


def get_graph_query_service(
    database_session: DatabaseSession, settings: AppSettings
) -> GraphQueryService:
    return GraphQueryService(
        graph_repository=GraphRepository(database_session),
        graph_query_repository=GraphQueryRepository(database_session),
        settings=settings,
    )
