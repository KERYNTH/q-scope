"""All SQL for processing jobs (extended in M2d with queueing and claiming)."""

import uuid

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.models import ProcessingJob
from app.models.processing_job import ACTIVE_JOB_STATUSES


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
