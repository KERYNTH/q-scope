"""Rows rejected during import, with the reason."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, allowed_values_check, created_at_column, primary_key_column

VALIDATION_ERROR_CODES = (
    "MISSING_COLUMN",
    "MISSING_VALUE",
    "INVALID_DECIMAL",
    "NEGATIVE_AMOUNT",
    "INVALID_TIMESTAMP",
    "INVALID_CURRENCY",
    "DUPLICATE_TRANSACTION_ID",
    "SELF_TRANSFER",
)
MAXIMUM_OFFENDING_VALUE_LENGTH = 200


class ImportValidationError(Base):
    __tablename__ = "import_validation_errors"
    __table_args__ = (
        CheckConstraint(
            allowed_values_check("error_code", VALIDATION_ERROR_CODES),
            name="error_code_allowed_values",
        ),
        CheckConstraint("row_number >= 0", name="row_number_non_negative"),
        CheckConstraint(
            "offending_value IS NULL OR "
            f"char_length(offending_value) <= {MAXIMUM_OFFENDING_VALUE_LENGTH}",
            name="offending_value_length",
        ),
        Index("ix_import_validation_errors_job_id_sequence_number", "job_id", "sequence_number"),
    )

    error_id: Mapped[uuid.UUID] = primary_key_column()
    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey(
            "processing_jobs.job_id",
            ondelete="CASCADE",
            name="fk_import_validation_errors_job_id_processing_jobs",
        ),
        nullable=False,
    )
    # Position in the job's issue list (ordered by row, then field): gives a stable page order.
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    # 1-based index of the data row after the header (blank lines still count as rows).
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    field_name: Mapped[str] = mapped_column(Text, nullable=False)
    error_code: Mapped[str] = mapped_column(Text, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    offending_value: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
