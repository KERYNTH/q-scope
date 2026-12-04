"""All SQL for processing jobs: the queue consumed by the worker (ADR-0004)."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import ProcessingJob
from app.models.processing_job import ACTIVE_JOB_STATUSES


class ActiveJobExistsError(Exception):
    """The dataset already has a queued or running job (database uniqueness rule)."""


class ProcessingJobRepository:
    def __init__(self, database_session: Session) -> None:
        self._database_session = database_session

    def has_active_job(self, dataset_id: uuid.UUID) -> bool:
        statement = select(
            exists().where(
                ProcessingJob.dataset_id == dataset_id,
                ProcessingJob.status.in_(ACTIVE_JOB_STATUSES),
            )
        )
        return bool(self._database_session.scalar(statement))

    def create_queued(
        self,
        *,
        dataset_id: uuid.UUID,
        requested_by_user_id: uuid.UUID,
        processing_options: dict[str, Any],
    ) -> ProcessingJob:
        """Queue a job. The partial unique index allows only one active job per dataset."""
        job = ProcessingJob(
            dataset_id=dataset_id,
            requested_by_user_id=requested_by_user_id,
            status="queued",
            processing_options=processing_options,
        )
        try:
            with self._database_session.begin_nested():
                self._database_session.add(job)
                self._database_session.flush()
        except IntegrityError:
            raise ActiveJobExistsError from None
        return job

    def find_by_id(self, job_id: uuid.UUID) -> ProcessingJob | None:
        return self._database_session.get(ProcessingJob, job_id)

    def list_page_for_dataset(
        self, dataset_id: uuid.UUID, *, page_number: int, page_size: int
    ) -> list[ProcessingJob]:
        statement = (
            select(ProcessingJob)
            .where(ProcessingJob.dataset_id == dataset_id)
            .order_by(ProcessingJob.created_at.desc(), ProcessingJob.job_id)
            .offset((page_number - 1) * page_size)
            .limit(page_size)
        )
        return list(self._database_session.scalars(statement))

    def count_for_dataset(self, dataset_id: uuid.UUID) -> int:
        statement = (
            select(func.count())
            .select_from(ProcessingJob)
            .where(ProcessingJob.dataset_id == dataset_id)
        )
        return self._database_session.scalar(statement) or 0

    def claim_next_queued(self) -> ProcessingJob | None:
        """Take the oldest queued job and mark it running.

        FOR UPDATE SKIP LOCKED means several workers can call this at once: each gets a
        different job, and none waits for another's lock.
        """
        statement = (
            select(ProcessingJob)
            .where(ProcessingJob.status == "queued")
            .order_by(ProcessingJob.created_at, ProcessingJob.job_id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        job = self._database_session.scalar(statement)
        if job is None:
            return None
        job.status = "running"
        job.started_at = datetime.now(UTC)
        self._database_session.flush()
        return job

    def list_running_started_before(self, cutoff: datetime) -> list[ProcessingJob]:
        statement = (
            select(ProcessingJob)
            .where(ProcessingJob.status == "running", ProcessingJob.started_at < cutoff)
            .with_for_update(skip_locked=True)
        )
        return list(self._database_session.scalars(statement))
