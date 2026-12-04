"""Dataset endpoints: create, list, read, delete, and upload a file."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.dependencies import (
    CurrentUser,
    WriterUser,
    get_client_ip_address,
    get_dataset_service,
    get_processing_job_service,
)
from app.core.errors import ApplicationError, ErrorCode
from app.schemas.common import PageMetadata
from app.schemas.dataset import DatasetCreateRequest, DatasetPage, DatasetResponse
from app.schemas.job import JobPage, JobResponse, ProcessDatasetRequest
from app.services.dataset_service import DatasetService
from app.services.processing_job_service import ProcessingJobService

router = APIRouter(prefix="/datasets", tags=["datasets"])

DatasetServiceDependency = Annotated[DatasetService, Depends(get_dataset_service)]
ClientIpAddress = Annotated[str | None, Depends(get_client_ip_address)]
ProcessingJobServiceDependency = Annotated[
    ProcessingJobService, Depends(get_processing_job_service)
]

UPLOAD_REQUEST_BODY_OPENAPI: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {
                        "file": {"type": "string", "format": "binary"},
                        "column_mapping": {
                            "type": "string",
                            "description": "JSON object mapping canonical field names to file "
                            "column names. Defaults to the canonical names.",
                        },
                    },
                }
            }
        },
    }
}


@router.post("", status_code=201, response_model=DatasetResponse, operation_id="create_dataset")
def create_dataset(
    create_request: DatasetCreateRequest,
    user: WriterUser,
    dataset_service: DatasetServiceDependency,
    client_ip_address: ClientIpAddress,
) -> DatasetResponse:
    """Register a dataset. Creating the same name again makes the next version."""
    dataset = dataset_service.create_dataset(user, create_request.name, client_ip_address)
    return DatasetResponse.model_validate(dataset)


@router.get("", response_model=DatasetPage, operation_id="list_datasets")
def list_datasets(
    _: CurrentUser,
    dataset_service: DatasetServiceDependency,
    page_number: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> DatasetPage:
    """All datasets in the workspace, newest first."""
    datasets, total_item_count = dataset_service.list_datasets(
        page_number=page_number, page_size=page_size
    )
    return DatasetPage(
        items=[DatasetResponse.model_validate(dataset) for dataset in datasets],
        page=PageMetadata(
            page_number=page_number, page_size=page_size, total_item_count=total_item_count
        ),
    )


@router.get("/{dataset_id}", response_model=DatasetResponse, operation_id="get_dataset")
def get_dataset(
    dataset_id: uuid.UUID, _: CurrentUser, dataset_service: DatasetServiceDependency
) -> DatasetResponse:
    return DatasetResponse.model_validate(dataset_service.get_dataset(dataset_id))


@router.delete("/{dataset_id}", status_code=204, operation_id="delete_dataset")
def delete_dataset(
    dataset_id: uuid.UUID,
    user: WriterUser,
    dataset_service: DatasetServiceDependency,
    client_ip_address: ClientIpAddress,
) -> Response:
    """Delete a dataset and everything derived from it (owner or admin)."""
    dataset_service.delete_dataset(user, dataset_id, client_ip_address)
    return Response(status_code=204)


@router.post(
    "/{dataset_id}/upload",
    response_model=DatasetResponse,
    operation_id="upload_dataset_file",
    openapi_extra=UPLOAD_REQUEST_BODY_OPENAPI,
)
async def upload_dataset_file(
    dataset_id: uuid.UUID,
    request: Request,
    user: WriterUser,
    dataset_service: DatasetServiceDependency,
    client_ip_address: ClientIpAddress,
) -> DatasetResponse:
    """Upload the CSV file for a dataset.

    The multipart body is read here, inside the handler, rather than declared as parameters:
    FastAPI would otherwise read the whole body before running the authentication dependency.
    """
    try:
        form = await request.form(max_files=1, max_fields=5)
    except StarletteHTTPException as error:
        if error.status_code != 400:
            raise
        # Starlette reports malformed multipart bodies and exceeded part limits as 400.
        raise _invalid_upload_field(
            "file", "the multipart body is malformed or has too many parts"
        ) from None
    try:
        uploaded_file = form.get("file")
        if not isinstance(uploaded_file, UploadFile):
            raise _invalid_upload_field("file", "a file part named 'file' is required")
        raw_column_mapping = form.get("column_mapping")
        if raw_column_mapping is not None and not isinstance(raw_column_mapping, str):
            raise _invalid_upload_field("column_mapping", "must be text, not a file")
        dataset = await run_in_threadpool(
            dataset_service.upload_file,
            user,
            dataset_id,
            stream=uploaded_file.file,
            original_file_name=uploaded_file.filename,
            raw_column_mapping=raw_column_mapping,
            ip_address=client_ip_address,
        )
    finally:
        await form.close()
    return DatasetResponse.model_validate(dataset)


@router.post(
    "/{dataset_id}/process",
    status_code=202,
    response_model=JobResponse,
    operation_id="start_dataset_processing",
)
def start_dataset_processing(
    dataset_id: uuid.UUID,
    user: WriterUser,
    job_service: ProcessingJobServiceDependency,
    client_ip_address: ClientIpAddress,
    process_request: ProcessDatasetRequest | None = None,
) -> JobResponse:
    """Queue validation and import of the uploaded file; poll GET /jobs/{job_id} for the result."""
    options = process_request.model_dump(exclude_none=True) if process_request else None
    job = job_service.start_processing(user, dataset_id, options, client_ip_address)
    return JobResponse.model_validate(job)


@router.get("/{dataset_id}/jobs", response_model=JobPage, operation_id="list_dataset_jobs")
def list_dataset_jobs(
    dataset_id: uuid.UUID,
    _: CurrentUser,
    job_service: ProcessingJobServiceDependency,
    page_number: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> JobPage:
    """Import jobs of a dataset, newest first, so a client can find one again after a reload."""
    items, total_item_count = job_service.list_jobs_for_dataset(
        dataset_id, page_number=page_number, page_size=page_size
    )
    return JobPage(
        items=[JobResponse.model_validate(item) for item in items],
        page=PageMetadata(
            page_number=page_number, page_size=page_size, total_item_count=total_item_count
        ),
    )


def _invalid_upload_field(field_name: str, message: str) -> ApplicationError:
    return ApplicationError(
        422,
        ErrorCode.VALIDATION_FAILED,
        "Invalid upload request",
        invalid_fields=[{"field_name": field_name, "message": message}],
    )
