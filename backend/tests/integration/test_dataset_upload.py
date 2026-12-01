"""Secure CSV upload: what is accepted, what is refused, and that failures leave nothing behind."""

import hashlib
import json
import uuid
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AuditLog, Dataset
from app.repositories.audit_log_repository import AuditLogRepository
from app.repositories.dataset_repository import DatasetRepository
from app.repositories.processing_job_repository import ProcessingJobRepository
from app.services.audit_service import AuditService
from app.services.authentication_service import AuthenticatedUser
from app.services.dataset_service import DatasetService
from app.storage.local_file_storage import LocalFileStorage
from tests.api_helpers import bearer, token_for
from tests.csv_builders import CANONICAL_HEADER, build_csv
from tests.factories import create_dataset, create_user_with_password

ClientFactory = Callable[..., TestClient]


class Scenario:
    """A researcher with a fresh, empty dataset, ready to upload to."""

    def __init__(self, session: Session, client: TestClient, storage_root: Path) -> None:
        self.session = session
        self.client = client
        self.storage_root = storage_root
        self.owner, _ = create_user_with_password(session)
        self.dataset = create_dataset(session, self.owner)
        session.commit()
        self.headers = bearer(token_for(self.owner.user_id))

    @property
    def url(self) -> str:
        return f"/api/v1/datasets/{self.dataset.dataset_id}/upload"

    def upload(
        self,
        content: bytes,
        *,
        filename: str = "transactions.csv",
        content_type: str = "text/csv",
        column_mapping: object | None = None,
        headers: dict[str, str] | None = None,
        url: str | None = None,
    ) -> httpx.Response:
        data = None
        if column_mapping is not None:
            text = column_mapping if isinstance(column_mapping, str) else json.dumps(column_mapping)
            data = {"column_mapping": text}
        return self.client.post(
            url or self.url,
            headers=self.headers if headers is None else headers,
            files={"file": (filename, content, content_type)},
            data=data,
        )

    def stored_files(self) -> list[Path]:
        return sorted(path for path in self.storage_root.rglob("*") if path.is_file())

    def reload(self) -> Dataset:
        self.session.expire_all()
        dataset = self.session.get(Dataset, self.dataset.dataset_id)
        assert dataset is not None
        return dataset


@pytest.fixture
def scenario(database_session: Session, make_client: ClientFactory, storage_root: Path) -> Scenario:
    return Scenario(database_session, make_client(), storage_root)


# ---- success ---------------------------------------------------------------------------------


def test_valid_upload_is_stored_hashed_and_registered(scenario: Scenario) -> None:
    content = build_csv()
    response = scenario.upload(content)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "uploaded"
    assert body["source_file_sha256"] == hashlib.sha256(content).hexdigest()
    assert body["original_file_name"] == "transactions.csv"
    assert body["column_mapping"] == {name: name for name in CANONICAL_HEADER}

    dataset = scenario.reload()
    assert dataset.status == "uploaded"
    (stored,) = scenario.stored_files()
    assert stored.read_bytes() == content
    assert stored.name == dataset.source_file_storage_key


def test_upload_is_audited_with_size_and_checksum(scenario: Scenario) -> None:
    content = build_csv()
    scenario.upload(content)
    scenario.session.expire_all()
    (event,) = scenario.session.scalars(select(AuditLog).where(AuditLog.action == "dataset.upload"))
    assert event.actor_user_id == scenario.owner.user_id and event.outcome == "success"
    assert event.resource_id == str(scenario.dataset.dataset_id)
    assert event.details == {
        "size_bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
        "original_file_name": "transactions.csv",
    }


def test_utf8_byte_order_mark_is_accepted(scenario: Scenario) -> None:
    assert scenario.upload(build_csv(bom=True)).status_code == 200


def test_file_with_only_a_header_row_is_accepted(scenario: Scenario) -> None:
    assert scenario.upload(build_csv(rows=[])).status_code == 200


def test_extra_columns_are_allowed_and_ignored_by_the_mapping(scenario: Scenario) -> None:
    content = build_csv(
        rows=[["T1", "A", "B", "1", "USD", "2020-01-01", "extra"]],
        header=[*CANONICAL_HEADER, "is_fraud"],
    )
    assert scenario.upload(content).status_code == 200


def test_custom_column_mapping_is_stored_and_returned(scenario: Scenario) -> None:
    content = build_csv(
        rows=[["T1", "A", "B", "9.99", "USD", "2020-01-01"]],
        header=["id", "from", "to", "amt", "cur", "ts"],
    )
    mapping = {
        "transaction_id": "id",
        "source_account": "from",
        "destination_account": "to",
        "amount": "amt",
        "currency": "cur",
        "timestamp": "ts",
    }
    response = scenario.upload(content, column_mapping=mapping)
    assert response.status_code == 200, response.text
    assert response.json()["column_mapping"] == mapping


# ---- file names are never trusted ------------------------------------------------------------


@pytest.mark.parametrize(
    ("submitted_name", "displayed_name"),
    [
        ("../../etc/passwd.csv", "passwd.csv"),
        ("C:\\Users\\victim\\data.csv", "data.csv"),
        ("nested/dir/report.csv", "report.csv"),
        ("x" * 400 + ".csv", ("x" * 400 + ".csv")[:255]),
    ],
)
def test_uploaded_name_is_only_a_cleaned_display_label(
    scenario: Scenario, submitted_name: str, displayed_name: str
) -> None:
    response = scenario.upload(build_csv(), filename=submitted_name)
    assert response.status_code == 200
    assert response.json()["original_file_name"] == displayed_name
    (stored,) = scenario.stored_files()
    assert stored.parent == scenario.storage_root / "files"
    assert len(stored.name) == 36 and stored.suffix == ".csv"  # 32 hex + ".csv"


def test_a_file_without_a_name_is_accepted_without_a_label(scenario: Scenario) -> None:
    response = scenario.upload(build_csv(), filename="")
    assert response.status_code in {200, 422}
    if response.status_code == 200:
        assert response.json()["original_file_name"] is None


# ---- content that must be refused (415), leaving nothing behind -------------------------------


REFUSED_CONTENT = {
    "empty": b"",
    "png": b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + bytes(range(256)),
    "nul_bytes": b"id,from\n1,a\x00b\n",
    "zip": b"PK\x03\x04\x14\x00\x00\x00\x08\x00",
    "latin1": "id,from,to,amount,currency,timestamp\n1,Café,B,1,USD,2020-01-01\n".encode("latin-1"),
    "semicolons": b"transaction_id;source_account;amount\nT1;A;1\n",
    "tabs": b"transaction_id\tsource_account\tamount\nT1\tA\t1\n",
    "ragged_rows": b"a,b,c\n1,2,3\n4,5\n",
    "duplicate_header": b"a,b,a\n1,2,3\n",
    "html": b"<!DOCTYPE html><html><body>not a csv</body></html>",
    "json": b'{"transactions": [{"id": 1}]}',
}


@pytest.mark.parametrize("content", REFUSED_CONTENT.values(), ids=REFUSED_CONTENT.keys())
def test_unacceptable_content_is_refused_even_when_labelled_as_csv(
    scenario: Scenario, content: bytes
) -> None:
    response = scenario.upload(content, filename="innocent.csv", content_type="text/csv")

    assert response.status_code == 415
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["error_code"] == "UNSUPPORTED_FILE_TYPE"
    assert scenario.stored_files() == []
    assert scenario.reload().status == "created"


def test_valid_csv_is_accepted_whatever_its_name_or_declared_type(scenario: Scenario) -> None:
    response = scenario.upload(
        build_csv(), filename="notes.exe", content_type="application/octet-stream"
    )
    assert response.status_code == 200


# ---- column mapping problems (422), leaving nothing behind -------------------------------------


def test_mapped_column_missing_from_the_header_is_reported_per_field(scenario: Scenario) -> None:
    mapping = {name: name for name in CANONICAL_HEADER} | {"amount": "total", "currency": "ccy"}
    response = scenario.upload(build_csv(), column_mapping=mapping)

    assert response.status_code == 422
    fields = {item["field_name"] for item in response.json()["invalid_fields"]}
    assert fields == {"column_mapping.amount", "column_mapping.currency"}
    assert scenario.stored_files() == []
    assert scenario.reload().status == "created"


@pytest.mark.parametrize(
    "bad_mapping",
    ["not json", "[]", '{"amount": "x"}', '{"transaction_id": 5}', "x" * 9000],
)
def test_malformed_column_mapping_is_rejected_before_anything_is_stored(
    scenario: Scenario, bad_mapping: str
) -> None:
    response = scenario.upload(build_csv(), column_mapping=bad_mapping)
    assert response.status_code == 422
    assert response.json()["error_code"] == "VALIDATION_FAILED"
    assert scenario.stored_files() == []


def test_a_failed_upload_can_be_retried_on_the_same_dataset(scenario: Scenario) -> None:
    assert scenario.upload(b"a;b;c\n1;2;3\n").status_code == 415
    assert scenario.upload(build_csv()).status_code == 200
    assert len(scenario.stored_files()) == 1


def test_request_without_a_file_part_is_422(scenario: Scenario) -> None:
    response = scenario.client.post(
        scenario.url, headers=scenario.headers, data={"column_mapping": "{}"}
    )
    assert response.status_code == 422
    assert {i["field_name"] for i in response.json()["invalid_fields"]} == {"file"}


def test_file_sent_in_the_mapping_field_is_422(scenario: Scenario) -> None:
    response = scenario.client.post(
        scenario.url,
        headers=scenario.headers,
        files={
            "file": ("a.csv", build_csv(), "text/csv"),
            "column_mapping": ("m.json", b"{}", "application/json"),
        },
    )
    assert response.status_code == 422


def test_more_than_one_file_is_refused(scenario: Scenario) -> None:
    response = scenario.client.post(
        scenario.url,
        headers=scenario.headers,
        files=[
            ("file", ("a.csv", build_csv(), "text/csv")),
            ("file", ("b.csv", build_csv(), "text/csv")),
        ],
    )
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert scenario.stored_files() == []


# ---- size limits (413) -----------------------------------------------------------------------


def test_file_over_the_configured_maximum_is_refused_and_leaves_no_trace(
    database_session: Session, make_client: ClientFactory, storage_root: Path
) -> None:
    small_limit = Scenario(database_session, make_client(max_upload_bytes=1000), storage_root)
    response = small_limit.upload(build_csv(rows=[["T", "A", "B", "1", "USD", "2020-01-01"]] * 100))

    assert response.status_code == 413
    assert response.json()["error_code"] == "FILE_TOO_LARGE"
    assert small_limit.stored_files() == []
    assert small_limit.reload().status == "created"


def test_file_exactly_at_the_maximum_is_accepted(
    database_session: Session, make_client: ClientFactory, storage_root: Path
) -> None:
    content = build_csv()
    exact = Scenario(database_session, make_client(max_upload_bytes=len(content)), storage_root)
    assert exact.upload(content).status_code == 200


def test_declared_length_far_over_the_limit_is_refused_without_reading_the_body(
    scenario: Scenario,
) -> None:
    limit = get_settings().max_upload_bytes
    response = scenario.client.post(
        scenario.url,
        headers={**scenario.headers, "content-length": str(limit + 5 * 1024 * 1024)},
        content=b"tiny",
    )
    assert response.status_code == 413
    assert response.json()["error_code"] == "FILE_TOO_LARGE"
    assert scenario.stored_files() == []


# ---- who may upload --------------------------------------------------------------------------


def test_upload_without_a_token_is_401_and_stores_nothing(scenario: Scenario) -> None:
    response = scenario.upload(build_csv(), headers={})
    assert response.status_code == 401
    assert scenario.stored_files() == []


def test_viewer_cannot_upload(scenario: Scenario, database_session: Session) -> None:
    viewer, _ = create_user_with_password(database_session, role="viewer")
    response = scenario.upload(build_csv(), headers=bearer(token_for(viewer.user_id)))
    assert response.status_code == 403
    assert scenario.stored_files() == []


def test_another_researcher_cannot_upload_to_someone_elses_dataset(
    scenario: Scenario, database_session: Session
) -> None:
    intruder, _ = create_user_with_password(database_session)
    response = scenario.upload(build_csv(), headers=bearer(token_for(intruder.user_id)))
    assert response.status_code == 403
    assert response.json()["error_code"] == "PERMISSION_DENIED"
    assert scenario.stored_files() == []
    assert scenario.reload().status == "created"


def test_admin_can_upload_to_someone_elses_dataset(
    scenario: Scenario, database_session: Session
) -> None:
    admin, _ = create_user_with_password(database_session, role="admin")
    response = scenario.upload(build_csv(), headers=bearer(token_for(admin.user_id)))
    assert response.status_code == 200


def test_upload_to_an_unknown_dataset_is_404(scenario: Scenario) -> None:
    response = scenario.upload(build_csv(), url=f"/api/v1/datasets/{uuid.uuid4()}/upload")
    assert response.status_code == 404
    assert scenario.stored_files() == []


def test_upload_with_a_malformed_dataset_id_is_422(scenario: Scenario) -> None:
    assert scenario.upload(build_csv(), url="/api/v1/datasets/not-a-uuid/upload").status_code == 422


# ---- a dataset takes exactly one file --------------------------------------------------------


def test_second_upload_is_a_conflict_and_the_first_file_is_untouched(scenario: Scenario) -> None:
    first = build_csv()
    assert scenario.upload(first).status_code == 200
    (original,) = scenario.stored_files()

    second = scenario.upload(build_csv(rows=[["T9", "X", "Y", "1", "USD", "2020-05-05"]]))

    assert second.status_code == 409
    assert second.json()["error_code"] == "DATASET_STATE_CONFLICT"
    assert scenario.stored_files() == [original]
    assert original.read_bytes() == first
    assert scenario.reload().source_file_sha256 == hashlib.sha256(first).hexdigest()


# ---- delete removes the file -----------------------------------------------------------------


def test_deleting_a_dataset_removes_its_stored_file(scenario: Scenario) -> None:
    scenario.upload(build_csv())
    assert len(scenario.stored_files()) == 1

    response = scenario.client.delete(
        f"/api/v1/datasets/{scenario.dataset.dataset_id}", headers=scenario.headers
    )

    assert response.status_code == 204
    assert scenario.stored_files() == []


def test_deleting_a_dataset_whose_file_is_already_missing_still_succeeds(
    scenario: Scenario,
) -> None:
    scenario.upload(build_csv())
    for path in scenario.stored_files():
        path.unlink()
    response = scenario.client.delete(
        f"/api/v1/datasets/{scenario.dataset.dataset_id}", headers=scenario.headers
    )
    assert response.status_code == 204


# ---- failure after the file was stored -------------------------------------------------------


def test_database_failure_after_storing_removes_the_file_and_changes_nothing(
    database_session: Session, storage_root: Path
) -> None:
    owner, _ = create_user_with_password(database_session)
    dataset = create_dataset(database_session, owner)
    database_session.commit()

    class ExplodingAudit(AuditService):
        def record(self, **_: object) -> None:  # type: ignore[override]
            raise RuntimeError("audit write failed")

    service = DatasetService(
        database_session,
        DatasetRepository(database_session),
        ProcessingJobRepository(database_session),
        ExplodingAudit(AuditLogRepository(database_session)),
        LocalFileStorage(storage_root),
        get_settings(),
    )
    user = AuthenticatedUser(owner.user_id, owner.email, owner.role)

    with (
        pytest.raises(RuntimeError, match="audit write failed"),
        open(_write_temp_csv(storage_root.parent), "rb") as stream,
    ):
        service.upload_file(
            user,
            dataset.dataset_id,
            stream=stream,
            original_file_name="x.csv",
            raw_column_mapping=None,
            ip_address=None,
        )

    assert [p for p in storage_root.rglob("*") if p.is_file()] == []
    database_session.expire_all()
    refreshed = database_session.get(Dataset, dataset.dataset_id)
    assert refreshed is not None and refreshed.status == "created"
    assert refreshed.source_file_sha256 is None


def _write_temp_csv(directory: Path) -> Path:
    path = directory / "source.csv"
    path.write_bytes(build_csv())
    return path
