"""Job endpoints: status and the rows rejected during an import."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import CurrentUser, get_processing_job_service
from app.schemas.common import PageMetadata
from app.schemas.job import JobResponse, ValidationErrorPage, ValidationErrorRecord
from app.services.processing_job_service import ProcessingJobService

router = APIRouter(prefix="/jobs", tags=["jobs"])

ProcessingJobServiceDependency = Annotated[
    ProcessingJobService, Depends(get_processing_job_service)
]


@router.get("/{job_id}", response_model=JobResponse, operation_id="get_job")
def get_job(
    job_id: uuid.UUID, _: CurrentUser, job_service: ProcessingJobServiceDependency
) -> JobResponse:
    """Status and counts of an import job. Poll this until `status` is succeeded or failed."""
    return JobResponse.model_validate(job_service.get_job(job_id))


@router.get(
    "/{job_id}/validation-errors",
    response_model=ValidationErrorPage,
    operation_id="list_job_validation_errors",
)
def list_job_validation_errors(
    job_id: uuid.UUID,
    _: CurrentUser,
    job_service: ProcessingJobServiceDependency,
    page_number: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> ValidationErrorPage:
    """Rows rejected by the import, ordered by row number then field."""
    items, total_item_count = job_service.list_validation_errors(
        job_id, page_number=page_number, page_size=page_size
    )
    return ValidationErrorPage(
        items=[ValidationErrorRecord.model_validate(item) for item in items],
        page=PageMetadata(
            page_number=page_number, page_size=page_size, total_item_count=total_item_count
        ),
    )
