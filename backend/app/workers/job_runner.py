"""Claims and runs import jobs. This is the worker's composition root: it builds the services."""

import logging

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.repositories.audit_log_repository import AuditLogRepository
from app.repositories.dataset_repository import DatasetRepository
from app.repositories.graph_repository import GraphRepository
from app.repositories.import_validation_error_repository import ImportValidationErrorRepository
from app.repositories.imported_data_repository import ImportedDataRepository
from app.repositories.processing_job_repository import ProcessingJobRepository
from app.services.audit_service import AuditService
from app.services.import_job_worker_service import ImportJobWorkerService
from app.storage.local_file_storage import FileStorage

logger = logging.getLogger(__name__)


class JobRunner:
    def __init__(self, engine: Engine, file_storage: FileStorage, settings: Settings) -> None:
        self._engine = engine
        self._file_storage = file_storage
        self._settings = settings

    def run_one_job(self) -> bool:
        """Claim and fully process one queued job. Returns False when the queue is empty."""
        with Session(self._engine, expire_on_commit=False) as claim_session:
            job_id = self._build_service(claim_session).claim_next_job()
        if job_id is None:
            return False
        logger.info("Processing job %s", job_id)
        # A fresh session for the work, so a failure cannot leave the claim's state behind.
        with Session(self._engine, expire_on_commit=False) as work_session:
            self._build_service(work_session).process_job(job_id)
        logger.info("Finished job %s", job_id)
        return True

    def recover_stale_jobs(self) -> int:
        with Session(self._engine, expire_on_commit=False) as session:
            count = self._build_service(session).fail_stale_jobs()
        if count:
            logger.warning("Marked %d stale job(s) as failed", count)
        return count

    def _build_service(self, session: Session) -> ImportJobWorkerService:
        audit_service = AuditService(AuditLogRepository(session))
        return ImportJobWorkerService(
            database_session=session,
            job_repository=ProcessingJobRepository(session),
            dataset_repository=DatasetRepository(session),
            imported_data_repository=ImportedDataRepository(session),
            validation_error_repository=ImportValidationErrorRepository(session),
            graph_repository=GraphRepository(session),
            audit_service=audit_service,
            file_storage=self._file_storage,
            settings=self._settings,
        )
