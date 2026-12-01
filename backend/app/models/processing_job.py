"""Processing jobs: the queue consumed by the worker (ADR-0004)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, allowed_values_check, created_at_column, primary_key_column

JOB_TYPES = ("import_and_build_graph",)
JOB_STATUSES = ("queued", "running", "succeeded", "failed")
ACTIVE_JOB_STATUSES = ("queued", "running")


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (
        CheckConstraint(
            allowed_values_check("job_type", JOB_TYPES), name="job_type_allowed_values"
        ),
        CheckConstraint(allowed_values_check("status", JOB_STATUSES), name="status_allowed_values"),
        CheckConstraint(
            "accepted_transaction_count IS NULL OR accepted_transaction_count >= 0",
            name="accepted_transaction_count_non_negative",
        ),
        CheckConstraint(
            "rejected_row_count IS NULL OR rejected_row_count >= 0",
            name="rejected_row_count_non_negative",
        ),
        CheckConstraint(
            "total_row_count IS NULL OR total_row_count >= 0",
            name="total_row_count_non_negative",
        ),
        # At most one queued-or-running job per dataset.
        Index(
            "uq_processing_jobs_dataset_id_active",
            "dataset_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
        # Supports the worker's "oldest queued job" claim query.
        Index("ix_processing_jobs_status_created_at", "status", "created_at"),
    )

    job_id: Mapped[uuid.UUID] = primary_key_column()
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey(
            "datasets.dataset_id", ondelete="CASCADE", name="fk_processing_jobs_dataset_id_datasets"
        ),
        nullable=False,
    )
    requested_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.user_id", name="fk_processing_jobs_requested_by_user_id_users"),
        nullable=False,
    )
    job_type: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="import_and_build_graph"
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="queued")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_message: Mapped[str | None] = mapped_column(Text)
    accepted_transaction_count: Mapped[int | None] = mapped_column(Integer)
    rejected_row_count: Mapped[int | None] = mapped_column(Integer)
    # Data rows read from the file (blank lines excluded): accepted + rejected = total.
    total_row_count: Mapped[int | None] = mapped_column(Integer)
    # True when more validation issues were found than the stored limit.
    validation_errors_truncated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    # Options requested for this run (for example the naive-timestamp policy), kept for
    # reproducibility and read by the worker.
    processing_options: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    # The graph this run produced, or reused when an identical graph already existed.
    resulting_graph_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey(
            "graphs.graph_id",
            ondelete="SET NULL",
            name="fk_processing_jobs_resulting_graph_id_graphs",
            # graphs and processing_jobs reference each other; adding this constraint after both
            # tables exist lets SQLAlchemy order them (the database schema is unchanged).
            use_alter=True,
        ),
    )
    created_at: Mapped[datetime] = created_at_column()
