"""Queueing an import job for a dataset and reading a job's results (the API side)."""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import ApplicationError, ErrorCode
from app.ingestion.processing_options import InvalidProcessingOptionsError, ProcessingOptions
from app.models import ImportValidationError, ProcessingJob
from app.repositories.dataset_repository import DatasetRepository
from app.repositories.import_validation_error_repository import ImportValidationErrorRepository
from app.repositories.processing_job_repository import (
    ActiveJobExistsError,
    ProcessingJobRepository,
)
from app.services.audit_service import AuditService
from app.services.authentication_service import AuthenticatedUser
from app.services.dataset_access import DatasetAccessPolicy

PROCESSABLE_STATUSES = ("uploaded", "ready", "failed")


class ProcessingJobService:
    def __init__(
        self,
        database_session: Session,
        dataset_repository: DatasetRepository,
        processing_job_repository: ProcessingJobRepository,
        validation_error_repository: ImportValidationErrorRepository,
        audit_service: AuditService,
    ) -> None:
        self._database_session = database_session
        self._dataset_repository = dataset_repository
        self._processing_job_repository = processing_job_repository
        self._validation_error_repository = validation_error_repository
        self._audit_service = audit_service
        self._access = DatasetAccessPolicy(database_session, audit_service)

    def start_processing(
        self,
        user: AuthenticatedUser,
        dataset_id: uuid.UUID,
        raw_options: dict[str, Any] | None,
        ip_address: str | None,
    ) -> ProcessingJob:
        """Queue an import-and-build-graph job. The worker picks it up and does the work."""
        self._access.require_writer_role(user)
        dataset = self._dataset_repository.find_by_id(dataset_id)
        if dataset is None:
            raise ApplicationError(404, ErrorCode.RESOURCE_NOT_FOUND, "Dataset not found")
        self._access.require_owner_or_admin(user, dataset, ip_address)
        options = _parse_options(raw_options)

        locked_dataset = self._dataset_repository.find_by_id_for_update(dataset_id)
        if locked_dataset is None:
            raise ApplicationError(404, ErrorCode.RESOURCE_NOT_FOUND, "Dataset not found")
        if locked_dataset.status == "processing" or self._processing_job_repository.has_active_job(
            dataset_id
        ):
            raise _job_already_active()
        if locked_dataset.status not in PROCESSABLE_STATUSES:
            raise ApplicationError(
                409,
                ErrorCode.DATASET_STATE_CONFLICT,
                "This dataset has no file to process",
                detail="Upload a CSV file to the dataset first.",
            )

        try:
            job = self._processing_job_repository.create_queued(
                dataset_id=dataset_id,
                requested_by_user_id=user.user_id,
                processing_options=options.to_dict(),
            )
        except ActiveJobExistsError:
            raise _job_already_active() from None
        locked_dataset.status = "processing"
        self._audit_service.record(
            action="job.queue",
            outcome="success",
            actor_user_id=user.user_id,
            resource_type="processing_job",
            resource_id=str(job.job_id),
            ip_address=ip_address,
            details={"dataset_id": str(dataset_id), "options": options.to_dict()},
        )
        self._database_session.commit()
        return job

    def get_job(self, job_id: uuid.UUID) -> ProcessingJob:
        job = self._processing_job_repository.find_by_id(job_id)
        if job is None:
            raise ApplicationError(404, ErrorCode.RESOURCE_NOT_FOUND, "Job not found")
        return job

    def list_jobs_for_dataset(
        self, dataset_id: uuid.UUID, *, page_number: int, page_size: int
    ) -> tuple[list[ProcessingJob], int]:
        if self._dataset_repository.find_by_id(dataset_id) is None:
            raise ApplicationError(404, ErrorCode.RESOURCE_NOT_FOUND, "Dataset not found")
        items = self._processing_job_repository.list_page_for_dataset(
            dataset_id, page_number=page_number, page_size=page_size
        )
        return items, self._processing_job_repository.count_for_dataset(dataset_id)

    def list_validation_errors(
        self, job_id: uuid.UUID, *, page_number: int, page_size: int
    ) -> tuple[list[ImportValidationError], int]:
        self.get_job(job_id)  # 404 for an unknown job
        items = self._validation_error_repository.list_page(
            job_id, page_number=page_number, page_size=page_size
        )
        return items, self._validation_error_repository.count_for_job(job_id)


def _parse_options(raw_options: dict[str, Any] | None) -> ProcessingOptions:
    try:
        return ProcessingOptions.from_mapping(raw_options)
    except InvalidProcessingOptionsError as error:
        raise ApplicationError(
            422,
            ErrorCode.VALIDATION_FAILED,
            "Invalid processing options",
            invalid_fields=[{"field_name": "options", "message": str(error)}],
        ) from None


def _job_already_active() -> ApplicationError:
    return ApplicationError(
        409,
        ErrorCode.JOB_ALREADY_ACTIVE,
        "This dataset is already being processed",
        detail="Wait for the running job to finish.",
    )
