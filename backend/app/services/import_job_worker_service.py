"""The worker side of an import job: claim it, read and validate the file, import, finish.

Everything that changes the imported data happens in ONE database transaction, so a job either
leaves a complete, consistent result or nothing at all. If anything goes wrong the transaction
is rolled back and the job is marked failed in a separate, small transaction.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.ingestion.column_mapping import parse_column_mapping
from app.ingestion.processing_options import ProcessingOptions
from app.ingestion.reading import MalformedFileError, read_raw_table
from app.ingestion.validation import ValidationOutcome, validate_transactions
from app.models import Dataset, ProcessingJob
from app.repositories.dataset_repository import DatasetRepository
from app.repositories.graph_repository import GraphRepository
from app.repositories.import_validation_error_repository import ImportValidationErrorRepository
from app.repositories.imported_data_repository import ImportedDataRepository
from app.repositories.processing_job_repository import ProcessingJobRepository
from app.services.audit_service import AuditService
from app.storage.local_file_storage import FileStorage

logger = logging.getLogger(__name__)

GENERIC_FAILURE_MESSAGE = "An internal error stopped the import. No data was imported."
WORKER_LOST_MESSAGE = (
    "The worker stopped before finishing this job. No data was imported; process the dataset again."
)


class JobFailedError(Exception):
    """An expected reason the job cannot succeed. The message is shown to the user."""


class ImportJobWorkerService:
    def __init__(
        self,
        database_session: Session,
        job_repository: ProcessingJobRepository,
        dataset_repository: DatasetRepository,
        imported_data_repository: ImportedDataRepository,
        validation_error_repository: ImportValidationErrorRepository,
        graph_repository: GraphRepository,
        audit_service: AuditService,
        file_storage: FileStorage,
        settings: Settings,
    ) -> None:
        self._database_session = database_session
        self._job_repository = job_repository
        self._dataset_repository = dataset_repository
        self._imported_data_repository = imported_data_repository
        self._validation_error_repository = validation_error_repository
        self._graph_repository = graph_repository
        self._audit_service = audit_service
        self._file_storage = file_storage
        self._settings = settings

    # ---- claiming ----------------------------------------------------------------------------

    def claim_next_job(self) -> uuid.UUID | None:
        """Mark the oldest queued job as running and return its id (None if there is none)."""
        job = self._job_repository.claim_next_queued()
        if job is None:
            self._database_session.rollback()
            return None
        self._audit_service.record(
            action="job.start",
            outcome="success",
            actor_user_id=job.requested_by_user_id,
            resource_type="processing_job",
            resource_id=str(job.job_id),
            details={"dataset_id": str(job.dataset_id)},
        )
        self._database_session.commit()
        return job.job_id

    def fail_stale_jobs(self) -> int:
        """Fail jobs left 'running' by a worker that died. Returns how many were failed."""
        cutoff = datetime.now(UTC) - timedelta(minutes=self._settings.stale_job_timeout_minutes)
        stale_jobs = self._job_repository.list_running_started_before(cutoff)
        for job in stale_jobs:
            self._mark_failed(job, WORKER_LOST_MESSAGE)
        self._database_session.commit()
        return len(stale_jobs)

    # ---- processing --------------------------------------------------------------------------

    def process_job(self, job_id: uuid.UUID) -> None:
        """Run a claimed job to completion. Never raises: failures are recorded on the job."""
        job = self._job_repository.find_by_id(job_id)
        if job is None or job.status != "running":
            return
        try:
            self._import(job)
        except JobFailedError as failure:
            self._database_session.rollback()
            self._record_failure(job_id, str(failure))
        except Exception:
            self._database_session.rollback()
            logger.exception("Import job %s failed unexpectedly", job_id)
            self._record_failure(job_id, GENERIC_FAILURE_MESSAGE)

    def _import(self, job: ProcessingJob) -> None:
        dataset = self._dataset_repository.find_by_id(job.dataset_id)
        if dataset is None or not dataset.source_file_storage_key or not dataset.column_mapping:
            raise JobFailedError("The dataset has no uploaded file to process.")
        options = ProcessingOptions.from_mapping(job.processing_options)
        outcome = self._read_and_validate(dataset, options)

        if outcome.accepted_row_count == 0:
            self._finish_without_data(job, dataset, outcome)
            return

        self._insert_accepted_rows(dataset, outcome)
        node_count = self._imported_data_repository.count_accounts(dataset.dataset_id)
        edge_count = self._imported_data_repository.count_transactions(dataset.dataset_id)
        graph_id = self._register_graph(job, dataset, options, node_count, edge_count)

        self._validation_error_repository.add_all(job.job_id, outcome.issues)
        self._set_counts(job, outcome)
        job.status = "succeeded"
        job.finished_at = datetime.now(UTC)
        job.resulting_graph_id = graph_id
        dataset.status = "ready"
        self._audit_job_finish(job, "success", outcome, graph_id=graph_id)
        self._database_session.commit()

    def _read_and_validate(self, dataset: Dataset, options: ProcessingOptions) -> ValidationOutcome:
        assert dataset.source_file_storage_key is not None  # checked by the caller
        mapping = parse_column_mapping(dataset.column_mapping)
        try:
            with self._file_storage.open_for_reading(dataset.source_file_storage_key) as stream:
                table = read_raw_table(stream, maximum_rows=self._settings.max_import_rows)
            return validate_transactions(
                table,
                mapping,
                options,
                maximum_issues=self._settings.max_stored_validation_errors,
            )
        except MalformedFileError as error:
            raise JobFailedError(f"The file could not be processed: {error}.") from None

    def _insert_accepted_rows(self, dataset: Dataset, outcome: ValidationOutcome) -> None:
        known_accounts: dict[str, uuid.UUID] = {}
        for batch in outcome.iter_accepted_batches(self._settings.import_batch_size):
            batch_account_ids = {r.source_account for r in batch} | {
                r.destination_account for r in batch
            }
            new_account_ids = batch_account_ids - known_accounts.keys()
            if new_account_ids:
                self._imported_data_repository.insert_accounts(dataset.dataset_id, new_account_ids)
                known_accounts.update(
                    self._imported_data_repository.find_account_ids(
                        dataset.dataset_id, new_account_ids
                    )
                )
            self._imported_data_repository.insert_transactions(
                dataset.dataset_id, batch, known_accounts
            )

    def _register_graph(
        self,
        job: ProcessingJob,
        dataset: Dataset,
        options: ProcessingOptions,
        node_count: int,
        edge_count: int,
    ) -> uuid.UUID:
        """Record the graph build, or reuse the latest graph if it is exactly the same build."""
        config = options.to_construction_config()
        latest = self._graph_repository.find_latest_for_dataset(dataset.dataset_id)
        if (
            latest is not None
            and latest.construction_config == config
            and latest.node_count == node_count
            and latest.edge_count == edge_count
        ):
            return latest.graph_id
        graph = self._graph_repository.create_next_version(
            dataset_id=dataset.dataset_id,
            construction_config=config,
            node_count=node_count,
            edge_count=edge_count,
            built_by_job_id=job.job_id,
        )
        self._audit_service.record(
            action="graph.build",
            outcome="success",
            actor_user_id=job.requested_by_user_id,
            resource_type="graph",
            resource_id=str(graph.graph_id),
            details={"nodes": node_count, "edges": edge_count, "version": graph.version_number},
        )
        return graph.graph_id

    def _finish_without_data(
        self, job: ProcessingJob, dataset: Dataset, outcome: ValidationOutcome
    ) -> None:
        """Every row was rejected (or there were none): keep the reasons, import nothing."""
        message = (
            "The file contains no data rows."
            if outcome.total_row_count == 0
            else f"No valid transactions: all {outcome.total_row_count} rows were rejected."
        )
        self._validation_error_repository.add_all(job.job_id, outcome.issues)
        self._set_counts(job, outcome)
        job.status = "failed"
        job.finished_at = datetime.now(UTC)
        job.failure_message = message
        dataset.status = "failed"
        self._audit_job_finish(job, "failure", outcome)
        self._database_session.commit()

    # ---- recording failures ------------------------------------------------------------------

    def _record_failure(self, job_id: uuid.UUID, message: str) -> None:
        """Mark the job failed in a fresh transaction (the import transaction was rolled back)."""
        job = self._job_repository.find_by_id(job_id)
        if job is None:
            return
        self._mark_failed(job, message)
        self._database_session.commit()

    def _mark_failed(self, job: ProcessingJob, message: str) -> None:
        job.status = "failed"
        job.finished_at = datetime.now(UTC)
        job.failure_message = message
        dataset = self._dataset_repository.find_by_id(job.dataset_id)
        if dataset is not None:
            dataset.status = "failed"
        self._audit_service.record(
            action="job.finish",
            outcome="failure",
            actor_user_id=job.requested_by_user_id,
            resource_type="processing_job",
            resource_id=str(job.job_id),
            details={"reason": message},
        )

    @staticmethod
    def _set_counts(job: ProcessingJob, outcome: ValidationOutcome) -> None:
        job.total_row_count = outcome.total_row_count
        job.accepted_transaction_count = outcome.accepted_row_count
        job.rejected_row_count = outcome.rejected_row_count
        job.validation_errors_truncated = outcome.issues_truncated

    def _audit_job_finish(
        self,
        job: ProcessingJob,
        outcome_label: str,
        outcome: ValidationOutcome,
        *,
        graph_id: uuid.UUID | None = None,
    ) -> None:
        details: dict[str, object] = {
            "total_rows": outcome.total_row_count,
            "accepted": outcome.accepted_row_count,
            "rejected": outcome.rejected_row_count,
        }
        if graph_id is not None:
            details["graph_id"] = str(graph_id)
        self._audit_service.record(
            action="job.finish",
            outcome=outcome_label,
            actor_user_id=job.requested_by_user_id,
            resource_type="processing_job",
            resource_id=str(job.job_id),
            details=details,
        )
