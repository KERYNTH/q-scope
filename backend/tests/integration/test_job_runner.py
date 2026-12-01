"""Worker mechanics: claiming without double-processing, queue order, dead-worker recovery."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Dataset, ProcessingJob
from tests.factories import create_dataset, create_job, create_user_with_password
from tests.pipeline_helpers import Pipeline, fixture_bytes

ClientFactory = Callable[..., TestClient]


@pytest.fixture
def pipeline(database_session: Session, make_client: ClientFactory, storage_root: Path) -> Pipeline:
    return Pipeline(database_session, make_client(), storage_root)


def queued_dataset(pipeline: Pipeline, name: str) -> tuple[object, str]:
    dataset_id = pipeline.upload_dataset(fixture_bytes("transactions_small_valid.csv"), name=name)
    response = pipeline.process(dataset_id)
    assert response.status_code == 202
    return dataset_id, response.json()["job_id"]


def events(session: Session, action: str) -> list[AuditLog]:
    session.expire_all()
    return list(session.scalars(select(AuditLog).where(AuditLog.action == action)))


# ---- the queue ---------------------------------------------------------------------------------


def test_an_empty_queue_means_nothing_to_do(pipeline: Pipeline) -> None:
    assert pipeline.run_worker() is False


def test_jobs_are_taken_oldest_first_one_at_a_time(pipeline: Pipeline) -> None:
    _, first_job = queued_dataset(pipeline, "first")
    _, second_job = queued_dataset(pipeline, "second")

    assert pipeline.run_worker() is True
    assert pipeline.job_row(first_job).status == "succeeded"
    assert pipeline.job_row(second_job).status == "queued"  # untouched until its turn

    assert pipeline.run_worker() is True
    assert pipeline.job_row(second_job).status == "succeeded"
    assert pipeline.run_worker() is False


def test_a_finished_job_is_never_picked_up_again(pipeline: Pipeline) -> None:
    queued_dataset(pipeline, "once")
    assert pipeline.run_worker() is True
    assert pipeline.run_worker() is False


# ---- several workers at once -------------------------------------------------------------------


def test_concurrent_workers_never_process_the_same_job_twice(pipeline: Pipeline) -> None:
    job_ids = [queued_dataset(pipeline, f"parallel-{index}")[1] for index in range(6)]

    def work_until_empty(_: int) -> int:
        processed = 0
        while pipeline.run_worker():
            processed += 1
        return processed

    with ThreadPoolExecutor(max_workers=3) as executor:
        processed_per_worker = list(executor.map(work_until_empty, range(3)))

    assert sum(processed_per_worker) == 6  # every job ran, none twice
    pipeline.session.expire_all()
    for job_id in job_ids:
        assert pipeline.job_row(job_id).status == "succeeded"
    started = [e.resource_id for e in events(pipeline.session, "job.start")]
    finished = [e.resource_id for e in events(pipeline.session, "job.finish")]
    assert sorted(started) == sorted(finished) == sorted(job_ids)  # exactly once each
    for dataset in pipeline.session.scalars(select(Dataset)):
        assert dataset.status == "ready"


def test_simultaneous_requests_to_process_one_dataset_queue_exactly_one_job(
    pipeline: Pipeline,
) -> None:
    dataset_id = pipeline.upload_dataset(fixture_bytes("transactions_small_valid.csv"))

    with ThreadPoolExecutor(max_workers=4) as executor:
        responses = list(executor.map(lambda _: pipeline.process(dataset_id), range(4)))

    codes = sorted(response.status_code for response in responses)
    assert codes == [202, 409, 409, 409]
    assert {r.json()["error_code"] for r in responses if r.status_code == 409} == {
        "JOB_ALREADY_ACTIVE"
    }
    pipeline.session.expire_all()
    assert len(list(pipeline.session.scalars(select(ProcessingJob)))) == 1


# ---- recovery from a worker that died ----------------------------------------------------------


def make_running_job(session: Session, *, started_minutes_ago: int) -> ProcessingJob:
    owner, _ = create_user_with_password(session)
    dataset = create_dataset(session, owner, status="processing")
    job = create_job(session, dataset, owner, status="running")
    job.started_at = datetime.now(UTC) - timedelta(minutes=started_minutes_ago)
    session.commit()
    return job


def test_a_job_abandoned_by_a_dead_worker_is_failed_and_its_dataset_unblocked(
    pipeline: Pipeline, database_session: Session
) -> None:
    abandoned = make_running_job(database_session, started_minutes_ago=60)

    assert pipeline.runner.recover_stale_jobs() == 1

    job = pipeline.job_row(abandoned.job_id)
    assert job.status == "failed" and job.finished_at is not None
    assert "worker stopped" in (job.failure_message or "")
    assert pipeline.dataset(abandoned.dataset_id).status == "failed"
    (event,) = events(database_session, "job.finish")
    assert event.outcome == "failure" and event.resource_id == str(abandoned.job_id)


def test_a_recently_started_job_is_left_alone(
    pipeline: Pipeline, database_session: Session
) -> None:
    active = make_running_job(database_session, started_minutes_ago=1)
    assert pipeline.runner.recover_stale_jobs() == 0
    assert pipeline.job_row(active.job_id).status == "running"
    assert pipeline.dataset(active.dataset_id).status == "processing"


def test_queued_jobs_are_never_treated_as_stale(
    pipeline: Pipeline, database_session: Session
) -> None:
    owner, _ = create_user_with_password(database_session)
    dataset = create_dataset(database_session, owner, status="processing")
    job = create_job(database_session, dataset, owner, status="queued")
    database_session.commit()
    assert pipeline.runner.recover_stale_jobs() == 0
    assert pipeline.job_row(job.job_id).status == "queued"


def test_a_dataset_failed_by_recovery_can_be_processed_again(
    pipeline: Pipeline, database_session: Session
) -> None:
    dataset_id = pipeline.upload_dataset(fixture_bytes("transactions_small_valid.csv"))
    queued = pipeline.process(dataset_id)
    job = pipeline.job_row(queued.json()["job_id"])
    job.status, job.started_at = "running", datetime.now(UTC) - timedelta(hours=2)
    database_session.commit()  # simulate a worker that claimed the job and then died

    assert pipeline.runner.recover_stale_jobs() == 1
    finished = pipeline.process_and_run(dataset_id)

    assert finished["status"] == "succeeded" and finished["accepted_transaction_count"] == 40
