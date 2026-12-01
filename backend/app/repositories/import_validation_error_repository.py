"""All SQL for the rows rejected during an import."""

import uuid
from collections.abc import Sequence

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.ingestion.records import ImportValidationIssue
from app.models import ImportValidationError

INSERT_BATCH_SIZE = 5_000


class ImportValidationErrorRepository:
    def __init__(self, database_session: Session) -> None:
        self._database_session = database_session

    def add_all(self, job_id: uuid.UUID, issues: Sequence[ImportValidationIssue]) -> None:
        """Store issues, numbering them 1, 2, 3... in the order given (the order shown to users)."""
        for start in range(0, len(issues), INSERT_BATCH_SIZE):
            rows = [
                {
                    "job_id": job_id,
                    "sequence_number": start + offset + 1,
                    "row_number": issue.row_number,
                    "field_name": issue.field_name,
                    "error_code": issue.error_code,
                    "message": issue.message,
                    "offending_value": issue.offending_value,
                }
                for offset, issue in enumerate(issues[start : start + INSERT_BATCH_SIZE])
            ]
            self._database_session.execute(insert(ImportValidationError), rows)

    def list_page(
        self, job_id: uuid.UUID, *, page_number: int, page_size: int
    ) -> list[ImportValidationError]:
        statement = (
            select(ImportValidationError)
            .where(ImportValidationError.job_id == job_id)
            .order_by(ImportValidationError.sequence_number)
            .offset((page_number - 1) * page_size)
            .limit(page_size)
        )
        return list(self._database_session.scalars(statement))

    def count_for_job(self, job_id: uuid.UUID) -> int:
        statement = (
            select(func.count())
            .select_from(ImportValidationError)
            .where(ImportValidationError.job_id == job_id)
        )
        return self._database_session.scalar(statement) or 0
