"""Dataset use cases: create, list, read, securely upload a file for, and delete datasets.

Authorisation rules (shared workspace, open question U5):
- Anyone authenticated may read datasets.
- Only admins and researchers may create datasets, and only the owner or an admin may upload to
  or delete a dataset. These rules are enforced here, not only in the router.
"""

import json
import logging
import re
import uuid
from typing import BinaryIO

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ApplicationError, ErrorCode
from app.ingestion.column_mapping import (
    ColumnMapping,
    InvalidColumnMappingError,
    MappingProblem,
    find_missing_columns,
    identity_column_mapping,
    parse_column_mapping,
)
from app.ingestion.file_inspection import (
    SAMPLE_SIZE_BYTES,
    UnsupportedFileContentError,
    inspect_csv_sample,
)
from app.models import Dataset
from app.repositories.dataset_repository import DatasetRepository
from app.repositories.processing_job_repository import ProcessingJobRepository
from app.services.audit_service import AuditService
from app.services.authentication_service import AuthenticatedUser
from app.storage.local_file_storage import FileStorage, FileTooLargeError

logger = logging.getLogger(__name__)

WRITER_ROLES = ("admin", "researcher")
MAXIMUM_COLUMN_MAPPING_TEXT_LENGTH = 8 * 1024
MAXIMUM_DISPLAY_FILE_NAME_LENGTH = 255
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")


class DatasetService:
    def __init__(
        self,
        database_session: Session,
        dataset_repository: DatasetRepository,
        processing_job_repository: ProcessingJobRepository,
        audit_service: AuditService,
        file_storage: FileStorage,
        settings: Settings,
    ) -> None:
        self._database_session = database_session
        self._dataset_repository = dataset_repository
        self._processing_job_repository = processing_job_repository
        self._audit_service = audit_service
        self._file_storage = file_storage
        self._settings = settings

    # ---- create / read -----------------------------------------------------------------------

    def create_dataset(self, user: AuthenticatedUser, name: str, ip_address: str | None) -> Dataset:
        self._require_writer_role(user)
        dataset = self._dataset_repository.create_next_version(
            owner_user_id=user.user_id, name=name
        )
        self._audit_service.record(
            action="dataset.create",
            outcome="success",
            actor_user_id=user.user_id,
            resource_type="dataset",
            resource_id=str(dataset.dataset_id),
            ip_address=ip_address,
            details={"name": dataset.name, "version_number": dataset.version_number},
        )
        self._database_session.commit()
        return dataset

    def list_datasets(self, *, page_number: int, page_size: int) -> tuple[list[Dataset], int]:
        items = self._dataset_repository.list_page(page_number=page_number, page_size=page_size)
        return items, self._dataset_repository.count_all()

    def get_dataset(self, dataset_id: uuid.UUID) -> Dataset:
        return self._get_dataset_or_404(dataset_id)

    # ---- upload ------------------------------------------------------------------------------

    def upload_file(
        self,
        user: AuthenticatedUser,
        dataset_id: uuid.UUID,
        *,
        stream: BinaryIO,
        original_file_name: str | None,
        raw_column_mapping: str | None,
        ip_address: str | None,
    ) -> Dataset:
        """Store, inspect and register the file. On any failure no file or row is left behind."""
        self._require_writer_role(user)
        dataset = self._get_dataset_or_404(dataset_id)
        self._require_owner_or_admin(user, dataset, ip_address)
        self._require_no_file_yet(dataset)
        column_mapping = self._parse_column_mapping(raw_column_mapping)

        try:
            stored_file = self._file_storage.save(
                stream, maximum_bytes=self._settings.max_upload_bytes
            )
        except FileTooLargeError:
            raise ApplicationError(
                413,
                ErrorCode.FILE_TOO_LARGE,
                "File too large",
                detail=f"The maximum file size is {self._settings.max_upload_bytes} bytes.",
            ) from None

        try:
            self._inspect_file_content(
                stored_file.storage_key, stored_file.size_bytes, column_mapping
            )
            locked_dataset = self._dataset_repository.find_by_id_for_update(dataset_id)
            if locked_dataset is None:
                raise _dataset_not_found()
            self._require_no_file_yet(locked_dataset)  # re-check under the row lock

            locked_dataset.source_file_sha256 = stored_file.sha256_hex
            locked_dataset.source_file_storage_key = stored_file.storage_key
            locked_dataset.original_file_name = sanitize_display_file_name(original_file_name)
            locked_dataset.column_mapping = column_mapping.to_dict()
            locked_dataset.status = "uploaded"
            self._audit_service.record(
                action="dataset.upload",
                outcome="success",
                actor_user_id=user.user_id,
                resource_type="dataset",
                resource_id=str(dataset_id),
                ip_address=ip_address,
                details={
                    "size_bytes": stored_file.size_bytes,
                    "sha256": stored_file.sha256_hex,
                    "original_file_name": locked_dataset.original_file_name,
                },
            )
            self._database_session.commit()
        except BaseException:
            self._database_session.rollback()
            self._file_storage.delete(stored_file.storage_key)
            raise
        return locked_dataset

    # ---- delete ------------------------------------------------------------------------------

    def delete_dataset(
        self, user: AuthenticatedUser, dataset_id: uuid.UUID, ip_address: str | None
    ) -> None:
        self._require_writer_role(user)
        dataset = self._get_dataset_or_404(dataset_id)
        self._require_owner_or_admin(user, dataset, ip_address)

        locked_dataset = self._dataset_repository.find_by_id_for_update(dataset_id)
        if locked_dataset is None:
            raise _dataset_not_found()
        if locked_dataset.status == "processing" or self._processing_job_repository.has_active_job(
            dataset_id
        ):
            raise ApplicationError(
                409,
                ErrorCode.DATASET_STATE_CONFLICT,
                "Dataset is being processed",
                detail="Wait for the running job to finish before deleting this dataset.",
            )

        storage_key = locked_dataset.source_file_storage_key
        self._audit_service.record(
            action="dataset.delete",
            outcome="success",
            actor_user_id=user.user_id,
            resource_type="dataset",
            resource_id=str(dataset_id),
            ip_address=ip_address,
            details={"name": locked_dataset.name, "version_number": locked_dataset.version_number},
        )
        self._dataset_repository.delete(locked_dataset)
        self._database_session.commit()

        # Remove the file only after the rows are gone. If this fails the file is an
        # unreferenced orphan (harmless; cleanup tracked in docs/roadmap.md).
        if storage_key:
            try:
                self._file_storage.delete(storage_key)
            except OSError:
                logger.warning("Could not remove stored file for deleted dataset %s", dataset_id)

    # ---- helpers -----------------------------------------------------------------------------

    def _get_dataset_or_404(self, dataset_id: uuid.UUID) -> Dataset:
        dataset = self._dataset_repository.find_by_id(dataset_id)
        if dataset is None:
            raise _dataset_not_found()
        return dataset

    @staticmethod
    def _require_writer_role(user: AuthenticatedUser) -> None:
        if user.role not in WRITER_ROLES:
            raise ApplicationError(
                403, ErrorCode.PERMISSION_DENIED, "You do not have permission to do this"
            )

    def _require_owner_or_admin(
        self, user: AuthenticatedUser, dataset: Dataset, ip_address: str | None
    ) -> None:
        if user.role == "admin" or dataset.owner_user_id == user.user_id:
            return
        self._audit_service.record(
            action="authorization.check",
            outcome="denied",
            actor_user_id=user.user_id,
            resource_type="dataset",
            resource_id=str(dataset.dataset_id),
            ip_address=ip_address,
            details={"reason": "not_owner"},
        )
        self._database_session.commit()
        raise ApplicationError(
            403,
            ErrorCode.PERMISSION_DENIED,
            "Only the dataset owner or an admin can change this dataset",
        )

    @staticmethod
    def _require_no_file_yet(dataset: Dataset) -> None:
        if dataset.status != "created":
            raise ApplicationError(
                409,
                ErrorCode.DATASET_STATE_CONFLICT,
                "This dataset already has a file",
                detail="Create a new dataset version to upload different data.",
            )

    @staticmethod
    def _parse_column_mapping(raw_column_mapping: str | None) -> ColumnMapping:
        if raw_column_mapping is None or not raw_column_mapping.strip():
            return identity_column_mapping()
        if len(raw_column_mapping) > MAXIMUM_COLUMN_MAPPING_TEXT_LENGTH:
            raise _invalid_mapping([MappingProblem("column_mapping", "is too long")])
        try:
            decoded = json.loads(raw_column_mapping)
        except ValueError:
            raise _invalid_mapping(
                [MappingProblem("column_mapping", "is not valid JSON")]
            ) from None
        try:
            return parse_column_mapping(decoded)
        except InvalidColumnMappingError as error:
            raise _invalid_mapping(error.problems) from None

    def _inspect_file_content(
        self, storage_key: str, size_bytes: int, column_mapping: ColumnMapping
    ) -> None:
        sample = self._file_storage.read_prefix(storage_key, SAMPLE_SIZE_BYTES)
        try:
            inspection = inspect_csv_sample(sample, is_whole_file=size_bytes <= SAMPLE_SIZE_BYTES)
        except UnsupportedFileContentError as error:
            raise ApplicationError(
                415,
                ErrorCode.UNSUPPORTED_FILE_TYPE,
                "Unsupported file content",
                detail=f"The file must be UTF-8 comma-separated text with a header row: {error}.",
            ) from None
        missing = find_missing_columns(column_mapping, inspection.header)
        if missing:
            raise _invalid_mapping(missing)


def sanitize_display_file_name(raw_file_name: str | None) -> str | None:
    """A safe label for showing the uploaded name. It is never used to build a path."""
    if not raw_file_name:
        return None
    base_name = re.split(r"[\\/]", raw_file_name)[-1]
    cleaned = _CONTROL_CHARACTERS.sub("", base_name).strip()
    return cleaned[:MAXIMUM_DISPLAY_FILE_NAME_LENGTH] or None


def _dataset_not_found() -> ApplicationError:
    return ApplicationError(404, ErrorCode.RESOURCE_NOT_FOUND, "Dataset not found")


def _invalid_mapping(problems: list[MappingProblem]) -> ApplicationError:
    return ApplicationError(
        422,
        ErrorCode.VALIDATION_FAILED,
        "Invalid column mapping",
        invalid_fields=[
            {"field_name": f"column_mapping.{problem.field_name}", "message": problem.message}
            if problem.field_name != "column_mapping"
            else {"field_name": "column_mapping", "message": problem.message}
            for problem in problems
        ],
    )
