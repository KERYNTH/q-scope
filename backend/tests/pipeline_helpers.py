"""Helpers that drive the whole pipeline: upload, queue a job, run the worker, read results."""

import json
import uuid
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_engine
from app.models import Account, AuditLog, Dataset, Graph, ProcessingJob, Transaction, User
from app.storage.local_file_storage import LocalFileStorage
from app.workers.job_runner import JobRunner
from tests.api_helpers import bearer, token_for
from tests.factories import create_user_with_password

FIXTURES = Path(__file__).parent / "fixtures"


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


class Pipeline:
    """One researcher, a client, and a worker that runs one queued job at a time on demand."""

    def __init__(
        self,
        session: Session,
        client: TestClient,
        storage_root: Path,
        *,
        settings: Settings | None = None,
    ) -> None:
        self.session = session
        self.client = client
        self.storage_root = storage_root
        self.owner: User
        self.owner, _ = create_user_with_password(session)
        self.headers = bearer(token_for(self.owner.user_id))
        self.settings = settings or get_settings()
        self.runner = JobRunner(get_engine(), LocalFileStorage(storage_root), self.settings)

    # ---- API calls ---------------------------------------------------------------------------

    def upload_dataset(
        self,
        content: bytes,
        *,
        name: str = "dataset",
        mapping: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> uuid.UUID:
        auth = headers or self.headers
        created = self.client.post("/api/v1/datasets", json={"name": name}, headers=auth)
        assert created.status_code == 201, created.text
        dataset_id = created.json()["dataset_id"]
        data = {"column_mapping": json.dumps(mapping)} if mapping else None
        uploaded = self.client.post(
            f"/api/v1/datasets/{dataset_id}/upload",
            headers=auth,
            files={"file": ("data.csv", content, "text/csv")},
            data=data,
        )
        assert uploaded.status_code == 200, uploaded.text
        return uuid.UUID(dataset_id)

    def process(
        self,
        dataset_id: uuid.UUID,
        *,
        body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        return self.client.post(
            f"/api/v1/datasets/{dataset_id}/process",
            headers=headers or self.headers,
            json=body,
        )

    def get_job(
        self, job_id: str | uuid.UUID, *, headers: dict[str, str] | None = None
    ) -> httpx.Response:
        return self.client.get(f"/api/v1/jobs/{job_id}", headers=headers or self.headers)

    def validation_errors(self, job_id: str | uuid.UUID, **params: object) -> dict[str, Any]:
        response = self.client.get(
            f"/api/v1/jobs/{job_id}/validation-errors", headers=self.headers, params=params
        )
        assert response.status_code == 200, response.text
        body: dict[str, Any] = response.json()
        return body

    # ---- worker ------------------------------------------------------------------------------

    def run_worker(self) -> bool:
        return self.runner.run_one_job()

    def process_and_run(self, dataset_id: uuid.UUID, **kwargs: Any) -> dict[str, Any]:
        """Queue a job, let the worker run it, and return the finished job as the API shows it."""
        queued = self.process(dataset_id, **kwargs)
        assert queued.status_code == 202, queued.text
        assert self.run_worker() is True
        finished = self.get_job(queued.json()["job_id"])
        assert finished.status_code == 200
        body: dict[str, Any] = finished.json()
        return body

    def upload_and_run(self, content: bytes, **kwargs: Any) -> tuple[uuid.UUID, dict[str, Any]]:
        dataset_id = self.upload_dataset(content, **kwargs)
        return dataset_id, self.process_and_run(dataset_id)

    # ---- database reads ----------------------------------------------------------------------

    def dataset(self, dataset_id: uuid.UUID) -> Dataset:
        self.session.expire_all()
        dataset = self.session.get(Dataset, dataset_id)
        assert dataset is not None
        return dataset

    def transactions(self, dataset_id: uuid.UUID) -> list[tuple[Transaction, str, str]]:
        """(transaction, source external id, destination external id) for the dataset."""
        self.session.expire_all()
        source = Account.__table__.alias("source_account")
        destination = Account.__table__.alias("destination_account")
        statement = (
            select(Transaction, source.c.external_account_id, destination.c.external_account_id)
            .join(source, source.c.account_id == Transaction.source_account_id)
            .join(destination, destination.c.account_id == Transaction.destination_account_id)
            .where(Transaction.dataset_id == dataset_id)
            .order_by(Transaction.source_transaction_id)
        )
        return [(t, s, d) for t, s, d in self.session.execute(statement).all()]

    def accounts(self, dataset_id: uuid.UUID) -> list[Account]:
        self.session.expire_all()
        return list(self.session.scalars(select(Account).where(Account.dataset_id == dataset_id)))

    def graphs(self, dataset_id: uuid.UUID) -> list[Graph]:
        self.session.expire_all()
        statement = (
            select(Graph).where(Graph.dataset_id == dataset_id).order_by(Graph.version_number)
        )
        return list(self.session.scalars(statement))

    def job_row(self, job_id: str | uuid.UUID) -> ProcessingJob:
        self.session.expire_all()
        job = self.session.get(ProcessingJob, uuid.UUID(str(job_id)))
        assert job is not None
        return job

    def audit_actions(self, *, resource_id: str | None = None) -> list[tuple[str, str]]:
        self.session.expire_all()
        statement = select(AuditLog).order_by(AuditLog.created_at)
        events = self.session.scalars(statement)
        return [
            (event.action, event.outcome)
            for event in events
            if resource_id is None or event.resource_id == resource_id
        ]

    def stored_files(self) -> list[Path]:
        return sorted(path for path in self.storage_root.rglob("*") if path.is_file())
