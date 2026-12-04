"""Job schemas (contract: ProcessDatasetRequest, JobResponse, ValidationErrorRecord/Page)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.schemas.common import PageMetadata


class ProcessDatasetRequest(BaseModel):
    """Optional processing options. Each has one supported value today."""

    model_config = ConfigDict(extra="forbid")

    self_transfer_policy: Literal["reject"] | None = None
    currency_policy: Literal["store_only"] | None = None
    naive_timestamp_policy: Literal["assume_utc"] | None = None


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    job_id: uuid.UUID
    dataset_id: uuid.UUID
    status: Literal["queued", "running", "succeeded", "failed"]
    started_at: datetime | None
    finished_at: datetime | None
    total_row_count: int | None
    accepted_transaction_count: int | None
    rejected_row_count: int | None
    validation_errors_truncated: bool
    failure_message: str | None
    resulting_graph_id: uuid.UUID | None
    created_at: datetime


class JobPage(BaseModel):
    items: list[JobResponse]
    page: PageMetadata


class ValidationErrorRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    row_number: int
    field_name: str
    error_code: str
    message: str
    offending_value: str | None


class ValidationErrorPage(BaseModel):
    items: list[ValidationErrorRecord]
    page: PageMetadata
