"""The full pipeline: upload, queue, worker validates and imports, results are exact and safe."""

import csv
import uuid
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Account, AuditLog, ImportValidationError, Transaction
from app.repositories.graph_repository import GraphRepository
from tests.api_helpers import bearer, token_for
from tests.factories import create_user_with_password
from tests.pipeline_helpers import FIXTURES, Pipeline, fixture_bytes

ClientFactory = Callable[..., TestClient]
PLACES = Decimal("0.0001")


@pytest.fixture
def pipeline(database_session: Session, make_client: ClientFactory, storage_root: Path) -> Pipeline:
    return Pipeline(database_session, make_client(), storage_root)


def read_fixture_rows(name: str) -> list[dict[str, str]]:
    with (FIXTURES / name).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def oracle_instant(text: str) -> datetime:
    """Independent expectation: stdlib ISO parsing, naive means UTC."""
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone(UTC)


# ---- a clean file, imported exactly ------------------------------------------------------------


def test_valid_file_is_imported_exactly_as_written(pipeline: Pipeline) -> None:
    dataset_id, job = pipeline.upload_and_run(fixture_bytes("transactions_small_valid.csv"))

    assert job["status"] == "succeeded", job
    assert (
        job["total_row_count"],
        job["accepted_transaction_count"],
        job["rejected_row_count"],
    ) == (40, 40, 0)
    assert job["validation_errors_truncated"] is False and job["failure_message"] is None
    assert pipeline.dataset(dataset_id).status == "ready"

    expected = read_fixture_rows("transactions_small_valid.csv")
    stored = {
        t.source_transaction_id: (t, source, destination)
        for t, source, destination in pipeline.transactions(dataset_id)
    }
    assert set(stored) == {row["transaction_id"] for row in expected}
    for row in expected:
        transaction, source, destination = stored[row["transaction_id"]]
        assert (source, destination) == (row["source_account"], row["destination_account"])
        assert transaction.amount == Decimal(row["amount"]).quantize(PLACES), row["transaction_id"]
        assert transaction.currency == row["currency"]
        assert transaction.occurred_at == oracle_instant(row["timestamp"]), row["transaction_id"]
        assert transaction.original_timestamp_text == row["timestamp"]
        assert transaction.extra_attributes == {
            "memo": row["memo"] or None,
            "is_fraud": row["is_fraud"],
        }


def test_graph_invariants_hold_for_the_imported_data(pipeline: Pipeline) -> None:
    dataset_id, _ = pipeline.upload_and_run(fixture_bytes("transactions_small_valid.csv"))
    expected = read_fixture_rows("transactions_small_valid.csv")
    stored = pipeline.transactions(dataset_id)

    distinct_accounts = {
        a for row in expected for a in (row["source_account"], row["destination_account"])
    }
    assert {
        a.external_account_id for a in pipeline.accounts(dataset_id)
    } == distinct_accounts  # |V|
    assert len(stored) == len(expected)  # |E| counts every event, parallel ones included

    out_degree = Counter(source for _, source, _ in stored)
    in_degree = Counter(destination for _, _, destination in stored)
    assert sum(out_degree.values()) == sum(in_degree.values()) == len(stored)

    parallel_a_to_b = [
        t for t, source, destination in stored if (source, destination) == ("A", "B")
    ]
    assert len(parallel_a_to_b) == 5  # parallel edges are preserved, not merged
    assert len({t.transaction_id for t, _, _ in stored}) == len(stored)


def test_import_records_a_graph_that_describes_how_it_was_built(pipeline: Pipeline) -> None:
    dataset_id, job = pipeline.upload_and_run(fixture_bytes("transactions_small_valid.csv"))
    (graph,) = pipeline.graphs(dataset_id)
    assert graph.version_number == 1
    assert (graph.node_count, graph.edge_count) == (8, 40)
    assert graph.construction_config == {
        "edge_model": "event",
        "self_transfer_policy": "reject",
        "currency_policy": "store_only",
        "naive_timestamp_policy": "assume_utc",
        "ingestion_rules_version": 1,
    }
    assert graph.built_by_job_id == uuid.UUID(job["job_id"])
    assert job["resulting_graph_id"] == str(graph.graph_id)


def test_each_stage_of_the_job_is_audited(pipeline: Pipeline) -> None:
    dataset_id, job = pipeline.upload_and_run(fixture_bytes("transactions_small_valid.csv"))
    pipeline.session.expire_all()
    events = {
        (e.action, e.outcome): e
        for e in pipeline.session.scalars(
            select(AuditLog).where(
                AuditLog.action.like("job.%") | (AuditLog.action == "graph.build")
            )
        )
    }
    assert set(events) == {
        ("job.queue", "success"),
        ("job.start", "success"),
        ("graph.build", "success"),
        ("job.finish", "success"),
    }
    assert events[("job.finish", "success")].details == {
        "total_rows": 40,
        "accepted": 40,
        "rejected": 0,
        "graph_id": job["resulting_graph_id"],
    }
    assert events[("job.queue", "success")].actor_user_id == pipeline.owner.user_id
    assert events[("job.queue", "success")].details == {
        "dataset_id": str(dataset_id),
        "options": {
            "self_transfer_policy": "reject",
            "currency_policy": "store_only",
            "naive_timestamp_policy": "assume_utc",
        },
    }


# ---- a file with every kind of problem ---------------------------------------------------------

EXPECTED_ISSUES = [
    (2, "amount", "INVALID_DECIMAL", "ten"),
    (3, "amount", "NEGATIVE_AMOUNT", "-5.00"),
    (4, "amount", "INVALID_DECIMAL", "1.23456"),
    (5, "timestamp", "INVALID_TIMESTAMP", "03/04/2020"),
    (6, "timestamp", "INVALID_TIMESTAMP", "1583056800"),
    (7, "currency", "INVALID_CURRENCY", "US"),
    (8, "destination_account", "SELF_TRANSFER", "A"),
    (9, "transaction_id", "MISSING_VALUE", None),
    (10, "source_account", "MISSING_VALUE", None),
    (11, "transaction_id", "DUPLICATE_TRANSACTION_ID", "T-OK-1"),
    (12, "amount", "INVALID_DECIMAL", "abc"),
    (12, "currency", "INVALID_CURRENCY", "usd1"),
    (12, "timestamp", "INVALID_TIMESTAMP", "not-a-date"),
]


def test_every_rule_reports_its_rows_and_the_rest_is_still_imported(pipeline: Pipeline) -> None:
    dataset_id, job = pipeline.upload_and_run(fixture_bytes("transactions_with_errors.csv"))

    assert job["status"] == "succeeded"
    assert (
        job["total_row_count"],
        job["accepted_transaction_count"],
        job["rejected_row_count"],
    ) == (14, 3, 11)
    page = pipeline.validation_errors(job["job_id"], page_size=200)
    assert [
        (i["row_number"], i["field_name"], i["error_code"], i["offending_value"])
        for i in page["items"]
    ] == EXPECTED_ISSUES
    assert page["page"] == {"page_number": 1, "page_size": 200, "total_item_count": 13}

    stored = {t.source_transaction_id: t for t, _, _ in pipeline.transactions(dataset_id)}
    assert set(stored) == {"T-OK-1", "T-OK-2", "T-OK-3"}
    assert stored["T-OK-1"].amount == Decimal("10.0000")  # the first valid T-OK-1 won
    assert stored["T-OK-2"].amount == Decimal("0.0001")
    assert stored["T-OK-3"].amount == Decimal("1234567890123456.0001")
    assert stored["T-OK-3"].occurred_at == datetime(2020, 1, 14, 21, 59, 59, tzinfo=UTC)


def test_accepted_plus_rejected_equals_total_and_nothing_rejected_was_stored(
    pipeline: Pipeline,
) -> None:
    dataset_id, job = pipeline.upload_and_run(fixture_bytes("transactions_with_errors.csv"))
    assert job["accepted_transaction_count"] + job["rejected_row_count"] == job["total_row_count"]
    assert len(pipeline.transactions(dataset_id)) == job["accepted_transaction_count"]
    accounts = {a.external_account_id for a in pipeline.accounts(dataset_id)}
    assert accounts == {"A", "B", "C"}  # only accounts of accepted rows exist


def test_validation_errors_are_paginated_in_a_stable_order(pipeline: Pipeline) -> None:
    _, job = pipeline.upload_and_run(fixture_bytes("transactions_with_errors.csv"))
    seen = []
    for page_number in (1, 2, 3):
        page = pipeline.validation_errors(job["job_id"], page_size=5, page_number=page_number)
        assert page["page"]["total_item_count"] == 13
        seen.extend((i["row_number"], i["field_name"]) for i in page["items"])
    assert seen == [(row, field) for row, field, _, _ in EXPECTED_ISSUES]
    assert pipeline.validation_errors(job["job_id"], page_size=5, page_number=4)["items"] == []


def test_stored_issue_list_can_be_capped_while_counts_stay_exact(
    database_session: Session, make_client: ClientFactory, storage_root: Path
) -> None:
    capped = Pipeline(
        database_session,
        make_client(),
        storage_root,
        settings=Pipeline(database_session, make_client(), storage_root).settings.model_copy(
            update={"max_stored_validation_errors": 5}
        ),
    )
    _, job = capped.upload_and_run(fixture_bytes("transactions_with_errors.csv"))
    assert job["status"] == "succeeded"
    assert job["validation_errors_truncated"] is True
    assert job["rejected_row_count"] == 11  # exact, although only 5 issues are stored
    assert capped.validation_errors(job["job_id"])["page"]["total_item_count"] == 5


# ---- column mapping and optional fields --------------------------------------------------------


def test_custom_mapping_stores_transaction_type_and_extra_columns(pipeline: Pipeline) -> None:
    mapping = {
        "transaction_id": "id",
        "source_account": "from_account",
        "destination_account": "to_account",
        "amount": "amt",
        "currency": "ccy",
        "timestamp": "when",
        "transaction_type": "kind",
    }
    dataset_id, job = pipeline.upload_and_run(
        fixture_bytes("transactions_column_aliases.csv"), mapping=mapping
    )

    assert job["status"] == "succeeded" and job["accepted_transaction_count"] == 4
    stored = {t.source_transaction_id: t for t, _, _ in pipeline.transactions(dataset_id)}
    assert [stored[k].transaction_type for k in ("P1", "P2", "P3", "P4")] == [
        "wire",
        "card",
        "wire",
        None,
    ]
    assert stored["P1"].extra_attributes == {"branch": "north"}  # mapped columns are not "extra"
    assert stored["P3"].amount == Decimal("5.2500") and stored["P3"].currency == "EUR"


# ---- running it again changes nothing ----------------------------------------------------------


def test_processing_a_ready_dataset_again_is_idempotent(pipeline: Pipeline) -> None:
    dataset_id, first = pipeline.upload_and_run(fixture_bytes("transactions_small_valid.csv"))
    before = {t.transaction_id for t, _, _ in pipeline.transactions(dataset_id)}
    accounts_before = {a.account_id for a in pipeline.accounts(dataset_id)}

    second = pipeline.process_and_run(dataset_id)

    assert second["job_id"] != first["job_id"]
    assert second["status"] == "succeeded"
    assert second["accepted_transaction_count"] == 40
    assert {t.transaction_id for t, _, _ in pipeline.transactions(dataset_id)} == before
    assert {a.account_id for a in pipeline.accounts(dataset_id)} == accounts_before
    assert len(pipeline.graphs(dataset_id)) == 1  # the identical graph is reused, not duplicated
    assert second["resulting_graph_id"] == first["resulting_graph_id"]
    assert pipeline.dataset(dataset_id).status == "ready"


def test_each_run_keeps_its_own_validation_errors(pipeline: Pipeline) -> None:
    dataset_id, first = pipeline.upload_and_run(fixture_bytes("transactions_with_errors.csv"))
    second = pipeline.process_and_run(dataset_id)
    assert pipeline.validation_errors(first["job_id"])["page"]["total_item_count"] == 13
    assert pipeline.validation_errors(second["job_id"])["page"]["total_item_count"] == 13
    assert len(pipeline.transactions(dataset_id)) == 3  # and no duplicates


# ---- jobs that fail ----------------------------------------------------------------------------


def nothing_imported(pipeline: Pipeline, dataset_id: uuid.UUID) -> bool:
    return (
        not pipeline.transactions(dataset_id)
        and not pipeline.accounts(dataset_id)
        and not pipeline.graphs(dataset_id)
    )


def test_a_file_where_every_row_is_bad_fails_but_keeps_the_reasons(pipeline: Pipeline) -> None:
    lines = [
        "transaction_id,source_account,destination_account,amount,currency,timestamp",
        "T1,A,A,1,USD,2020-01-01",  # self transfer
        "T2,A,B,x,USD,2020-01-01",  # bad amount
    ]
    dataset_id, job = pipeline.upload_and_run(("\n".join(lines) + "\n").encode())

    assert job["status"] == "failed"
    assert job["failure_message"] == "No valid transactions: all 2 rows were rejected."
    assert (
        job["total_row_count"],
        job["accepted_transaction_count"],
        job["rejected_row_count"],
    ) == (2, 0, 2)
    assert job["resulting_graph_id"] is None
    assert pipeline.dataset(dataset_id).status == "failed"
    assert nothing_imported(pipeline, dataset_id)
    assert [
        (i["row_number"], i["error_code"])
        for i in pipeline.validation_errors(job["job_id"])["items"]
    ] == [
        (1, "SELF_TRANSFER"),
        (2, "INVALID_DECIMAL"),
    ]


def test_a_file_with_a_header_and_no_rows_fails_clearly(pipeline: Pipeline) -> None:
    dataset_id, job = pipeline.upload_and_run(
        b"transaction_id,source_account,destination_account,amount,currency,timestamp\n"
    )
    assert job["status"] == "failed" and job["failure_message"] == "The file contains no data rows."
    assert nothing_imported(pipeline, dataset_id)


def test_a_row_with_too_many_columns_fails_the_whole_file_and_imports_nothing(
    pipeline: Pipeline,
) -> None:
    # The upload inspection only samples the first 50 rows, so the bad row comes after them.
    lines = ["transaction_id,source_account,destination_account,amount,currency,timestamp"]
    lines += [f"T{i},A,B,1,USD,2020-01-01" for i in range(80)]
    lines.append("T-BAD,A,B,1,USD,2020-01-01,SURPLUS")
    dataset_id, job = pipeline.upload_and_run(("\n".join(lines) + "\n").encode())
    assert job["status"] == "failed"
    assert job["failure_message"] == (
        "The file could not be processed: a row has more columns than the header."
    )
    assert nothing_imported(pipeline, dataset_id)
    assert pipeline.dataset(dataset_id).status == "failed"


def test_invalid_utf8_after_the_inspected_prefix_fails_the_job_cleanly(pipeline: Pipeline) -> None:
    header = b"transaction_id,source_account,destination_account,amount,currency,timestamp\n"
    good_rows = b"".join(f"T{i},A,B,1,USD,2020-01-01\n".encode() for i in range(4000))  # > 64 KiB
    content = header + good_rows + b"T-BAD,\xff,B,1,USD,2020-01-01\n"
    assert len(content) > 70_000
    dataset_id, job = pipeline.upload_and_run(content)  # the upload inspection only sees the prefix
    assert job["status"] == "failed" and "not valid UTF-8" in job["failure_message"]
    assert nothing_imported(pipeline, dataset_id)


def test_a_file_over_the_row_limit_fails(
    database_session: Session, make_client: ClientFactory, storage_root: Path
) -> None:
    base = Pipeline(database_session, make_client(), storage_root)
    small = Pipeline(
        database_session,
        make_client(),
        storage_root,
        settings=base.settings.model_copy(update={"max_import_rows": 5}),
    )
    dataset_id, job = small.upload_and_run(fixture_bytes("transactions_small_valid.csv"))
    assert job["status"] == "failed"
    assert (
        job["failure_message"]
        == "The file could not be processed: the file has 40 data rows; the maximum is 5."
    )
    assert nothing_imported(small, dataset_id)


def test_a_failed_dataset_can_be_processed_again_after_the_cause_is_fixed(
    pipeline: Pipeline, storage_root: Path
) -> None:
    dataset_id, failed = pipeline.upload_and_run(
        b"transaction_id,source_account,destination_account,amount,currency,timestamp\nT1,A,A,1,USD,2020-01-01\n"
    )
    assert failed["status"] == "failed"
    again = pipeline.process(dataset_id)
    assert again.status_code == 202  # failed datasets may be retried


def test_the_stored_file_going_missing_fails_the_job_without_leaking_details(
    pipeline: Pipeline,
) -> None:
    dataset_id = pipeline.upload_dataset(fixture_bytes("transactions_small_valid.csv"))
    for path in pipeline.stored_files():
        path.unlink()
    job = pipeline.process_and_run(dataset_id)
    assert job["status"] == "failed"
    assert job["failure_message"] == "An internal error stopped the import. No data was imported."
    assert (
        "Error" not in job["failure_message"]
        and str(pipeline.storage_root) not in job["failure_message"]
    )
    assert nothing_imported(pipeline, dataset_id)


def test_an_unexpected_error_midway_rolls_everything_back(
    pipeline: Pipeline, monkeypatch: pytest.MonkeyPatch
) -> None:
    dataset_id = pipeline.upload_dataset(fixture_bytes("transactions_small_valid.csv"))

    def explode(self: GraphRepository, **_: object) -> None:
        raise RuntimeError("simulated failure after the rows were inserted")

    monkeypatch.setattr(GraphRepository, "create_next_version", explode)
    job = pipeline.process_and_run(dataset_id)

    assert job["status"] == "failed"
    assert job["failure_message"] == "An internal error stopped the import. No data was imported."
    assert "simulated" not in str(job)
    assert nothing_imported(pipeline, dataset_id)  # the rows inserted before the error are gone
    assert pipeline.dataset(dataset_id).status == "failed"
    assert ("job.finish", "failure") in pipeline.audit_actions(resource_id=job["job_id"])


def test_an_import_in_progress_leaves_no_partial_state_visible(
    pipeline: Pipeline, database_session: Session
) -> None:
    dataset_id = pipeline.upload_dataset(fixture_bytes("transactions_small_valid.csv"))
    queued = pipeline.process(dataset_id)
    assert queued.json()["status"] == "queued"
    assert pipeline.dataset(dataset_id).status == "processing"
    assert pipeline.transactions(dataset_id) == []  # nothing is imported until the worker runs
    assert database_session.scalar(select(func.count()).select_from(Transaction)) == 0


# ---- the queueing endpoint: rules and permissions ----------------------------------------------


def test_processing_before_any_upload_is_a_conflict(pipeline: Pipeline) -> None:
    created = pipeline.client.post(
        "/api/v1/datasets", json={"name": "empty"}, headers=pipeline.headers
    )
    response = pipeline.process(uuid.UUID(created.json()["dataset_id"]))
    assert response.status_code == 409
    assert response.json()["error_code"] == "DATASET_STATE_CONFLICT"


def test_a_second_request_while_a_job_is_active_is_refused(pipeline: Pipeline) -> None:
    dataset_id = pipeline.upload_dataset(fixture_bytes("transactions_small_valid.csv"))
    assert pipeline.process(dataset_id).status_code == 202
    second = pipeline.process(dataset_id)
    assert second.status_code == 409 and second.json()["error_code"] == "JOB_ALREADY_ACTIVE"


def test_queueing_returns_a_queued_job_and_marks_the_dataset_processing(pipeline: Pipeline) -> None:
    dataset_id = pipeline.upload_dataset(fixture_bytes("transactions_small_valid.csv"))
    response = pipeline.process(dataset_id)
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "queued" and body["dataset_id"] == str(dataset_id)
    assert body["started_at"] is None and body["finished_at"] is None
    assert body["accepted_transaction_count"] is None and body["resulting_graph_id"] is None
    assert pipeline.dataset(dataset_id).status == "processing"
    assert pipeline.job_row(body["job_id"]).processing_options == {
        "self_transfer_policy": "reject",
        "currency_policy": "store_only",
        "naive_timestamp_policy": "assume_utc",
    }


@pytest.mark.parametrize("body", [None, {}, {"naive_timestamp_policy": "assume_utc"}])
def test_valid_option_bodies_are_accepted(pipeline: Pipeline, body: dict[str, str] | None) -> None:
    dataset_id = pipeline.upload_dataset(fixture_bytes("transactions_small_valid.csv"))
    assert pipeline.process(dataset_id, body=body).status_code == 202


@pytest.mark.parametrize(
    "body",
    [
        {"naive_timestamp_policy": "assume_local"},
        {"self_transfer_policy": "allow"},
        {"unknown_option": "x"},
        {"currency_policy": 5},
    ],
)
def test_unsupported_options_are_refused_and_no_job_is_created(
    pipeline: Pipeline, body: dict[str, object]
) -> None:
    dataset_id = pipeline.upload_dataset(fixture_bytes("transactions_small_valid.csv"))
    response = pipeline.process(dataset_id, body=body)
    assert response.status_code == 422 and response.json()["error_code"] == "VALIDATION_FAILED"
    assert pipeline.dataset(dataset_id).status == "uploaded"


def test_viewer_cannot_queue_a_job(pipeline: Pipeline, database_session: Session) -> None:
    dataset_id = pipeline.upload_dataset(fixture_bytes("transactions_small_valid.csv"))
    viewer, _ = create_user_with_password(database_session, role="viewer")
    response = pipeline.process(dataset_id, headers=bearer(token_for(viewer.user_id)))
    assert response.status_code == 403
    assert pipeline.dataset(dataset_id).status == "uploaded"


def test_another_researcher_cannot_process_someone_elses_dataset(
    pipeline: Pipeline, database_session: Session
) -> None:
    dataset_id = pipeline.upload_dataset(fixture_bytes("transactions_small_valid.csv"))
    intruder, _ = create_user_with_password(database_session)
    response = pipeline.process(dataset_id, headers=bearer(token_for(intruder.user_id)))
    assert response.status_code == 403 and response.json()["error_code"] == "PERMISSION_DENIED"
    assert pipeline.dataset(dataset_id).status == "uploaded"
    denied = database_session.scalars(select(AuditLog).where(AuditLog.outcome == "denied")).all()
    assert [(e.actor_user_id, e.resource_id) for e in denied] == [
        (intruder.user_id, str(dataset_id))
    ]


def test_admin_can_process_someone_elses_dataset(
    pipeline: Pipeline, database_session: Session
) -> None:
    dataset_id = pipeline.upload_dataset(fixture_bytes("transactions_small_valid.csv"))
    admin, _ = create_user_with_password(database_session, role="admin")
    assert pipeline.process(dataset_id, headers=bearer(token_for(admin.user_id))).status_code == 202


def test_unknown_dataset_is_404_and_no_token_is_401(pipeline: Pipeline) -> None:
    assert pipeline.process(uuid.uuid4()).status_code == 404
    assert pipeline.client.post(f"/api/v1/datasets/{uuid.uuid4()}/process").status_code == 401


# ---- reading jobs ------------------------------------------------------------------------------


def test_every_role_can_read_a_job_and_its_errors(
    pipeline: Pipeline, database_session: Session
) -> None:
    _, job = pipeline.upload_and_run(fixture_bytes("transactions_with_errors.csv"))
    for role in ("admin", "researcher", "viewer"):
        user, _ = create_user_with_password(database_session, role=role)
        headers = bearer(token_for(user.user_id))
        assert pipeline.get_job(job["job_id"], headers=headers).status_code == 200
        errors = pipeline.client.get(
            f"/api/v1/jobs/{job['job_id']}/validation-errors", headers=headers
        )
        assert errors.status_code == 200


def test_unknown_malformed_and_unauthenticated_job_requests(pipeline: Pipeline) -> None:
    assert pipeline.get_job(uuid.uuid4()).status_code == 404
    assert pipeline.get_job("not-a-uuid").status_code == 422
    assert pipeline.client.get(f"/api/v1/jobs/{uuid.uuid4()}").status_code == 401
    assert (
        pipeline.client.get(
            f"/api/v1/jobs/{uuid.uuid4()}/validation-errors", headers=pipeline.headers
        ).status_code
        == 404
    )
    assert pipeline.client.get(f"/api/v1/jobs/{uuid.uuid4()}/validation-errors").status_code == 401


@pytest.mark.parametrize("params", [{"page_size": 0}, {"page_size": 201}, {"page_number": 0}])
def test_validation_error_pagination_is_validated(
    pipeline: Pipeline, params: dict[str, int]
) -> None:
    _, job = pipeline.upload_and_run(fixture_bytes("transactions_with_errors.csv"))
    response = pipeline.client.get(
        f"/api/v1/jobs/{job['job_id']}/validation-errors", headers=pipeline.headers, params=params
    )
    assert response.status_code == 422


# ---- deleting what was imported ----------------------------------------------------------------


def test_deleting_a_processed_dataset_removes_all_of_it_and_its_file(
    pipeline: Pipeline, database_session: Session
) -> None:
    dataset_id, job = pipeline.upload_and_run(fixture_bytes("transactions_with_errors.csv"))
    assert pipeline.stored_files()

    response = pipeline.client.delete(f"/api/v1/datasets/{dataset_id}", headers=pipeline.headers)

    assert response.status_code == 204
    for model in (Transaction, Account, ImportValidationError):
        assert database_session.scalar(select(func.count()).select_from(model)) == 0, model.__name__
    assert pipeline.get_job(job["job_id"]).status_code == 404
    assert pipeline.stored_files() == []


# ---- a larger file -----------------------------------------------------------------------------


def test_a_larger_file_imports_correctly_in_batches(
    database_session: Session, make_client: ClientFactory, storage_root: Path
) -> None:
    pipeline = Pipeline(
        database_session,
        make_client(),
        storage_root,
        settings=Pipeline(database_session, make_client(), storage_root).settings.model_copy(
            update={"import_batch_size": 1500}
        ),
    )
    rows = [
        f"TX{i},ACC{i % 300},ACC{(i * 7 + 1) % 300},"
        f"{i % 1000}.{i % 10000:04d},USD,2021-01-01T00:00:00Z\n"
        for i in range(20_000)
        if i % 300 != (i * 7 + 1) % 300
    ]
    content = (
        "transaction_id,source_account,destination_account,amount,currency,timestamp\n"
        + "".join(rows)
    ).encode()

    dataset_id, job = pipeline.upload_and_run(content)

    assert job["status"] == "succeeded" and job["accepted_transaction_count"] == len(rows)
    assert len(pipeline.transactions(dataset_id)) == len(rows)
    assert len(pipeline.accounts(dataset_id)) <= 300
    (graph,) = pipeline.graphs(dataset_id)
    assert graph.edge_count == len(rows)
