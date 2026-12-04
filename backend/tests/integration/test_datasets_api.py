"""Dataset endpoints: create, list, read, delete, and who may do what."""

import uuid
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, Dataset, User
from tests.api_helpers import bearer, token_for
from tests.factories import (
    create_dataset,
    create_job,
    create_user_with_password,
)

DATASETS_URL = "/api/v1/datasets"

ClientFactory = Callable[..., TestClient]


def headers_for(session: Session, role: str = "researcher") -> tuple[User, dict[str, str]]:
    user, _ = create_user_with_password(session, role=role)
    return user, bearer(token_for(user.user_id))


def audit_events(session: Session, action: str) -> list[AuditLog]:
    session.expire_all()
    return list(session.scalars(select(AuditLog).where(AuditLog.action == action)))


def count_datasets(session: Session) -> int:
    session.expire_all()
    return session.scalar(select(func.count()).select_from(Dataset)) or 0


# ---- create ----------------------------------------------------------------------------------


def test_researcher_creates_a_dataset_owned_by_them(
    make_client: ClientFactory, database_session: Session
) -> None:
    user, headers = headers_for(database_session)
    response = make_client().post(DATASETS_URL, json={"name": "payments"}, headers=headers)

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "payments"
    assert body["version_number"] == 1
    assert body["status"] == "created"
    assert body["owner_user_id"] == str(user.user_id)
    assert body["original_file_name"] is None and body["source_file_sha256"] is None
    assert body["column_mapping"] is None
    uuid.UUID(body["dataset_id"])


def test_creating_the_same_name_again_makes_the_next_version(
    make_client: ClientFactory, database_session: Session
) -> None:
    _, headers = headers_for(database_session)
    client = make_client()
    versions = [
        client.post(DATASETS_URL, json={"name": "payments"}, headers=headers).json()[
            "version_number"
        ]
        for _ in range(3)
    ]
    other_name = client.post(DATASETS_URL, json={"name": "other"}, headers=headers).json()
    assert versions == [1, 2, 3]
    assert other_name["version_number"] == 1


def test_version_numbers_are_per_owner(
    make_client: ClientFactory, database_session: Session
) -> None:
    _, first_headers = headers_for(database_session)
    _, second_headers = headers_for(database_session)
    client = make_client()
    client.post(DATASETS_URL, json={"name": "payments"}, headers=first_headers)
    second = client.post(DATASETS_URL, json={"name": "payments"}, headers=second_headers)
    assert second.json()["version_number"] == 1


def test_name_is_trimmed(make_client: ClientFactory, database_session: Session) -> None:
    _, headers = headers_for(database_session)
    response = make_client().post(DATASETS_URL, json={"name": "  spaced name \t"}, headers=headers)
    assert response.json()["name"] == "spaced name"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"name": ""},
        {"name": "   "},
        {"name": "x" * 201},
        {"name": "bad\x00name"},
        {"name": "line\nbreak"},
        {"name": 5},
        {"name": "ok", "owner_user_id": str(uuid.uuid4())},
    ],
)
def test_invalid_names_and_unexpected_fields_are_rejected(
    make_client: ClientFactory, database_session: Session, body: dict[str, object]
) -> None:
    _, headers = headers_for(database_session)
    response = make_client().post(DATASETS_URL, json=body, headers=headers)
    assert response.status_code == 422
    assert response.json()["error_code"] == "VALIDATION_FAILED"
    assert count_datasets(database_session) == 0


def test_creation_is_audited(make_client: ClientFactory, database_session: Session) -> None:
    user, headers = headers_for(database_session)
    created = make_client().post(DATASETS_URL, json={"name": "payments"}, headers=headers).json()
    (event,) = audit_events(database_session, "dataset.create")
    assert event.actor_user_id == user.user_id and event.outcome == "success"
    assert event.resource_id == created["dataset_id"]
    assert event.details == {"name": "payments", "version_number": 1}


def test_viewer_cannot_create_and_the_denial_is_audited(
    make_client: ClientFactory, database_session: Session
) -> None:
    viewer, headers = headers_for(database_session, "viewer")
    response = make_client().post(DATASETS_URL, json={"name": "payments"}, headers=headers)
    assert response.status_code == 403
    assert count_datasets(database_session) == 0
    (denied,) = audit_events(database_session, "authorization.check")
    assert denied.actor_user_id == viewer.user_id and denied.outcome == "denied"


def test_creating_without_a_token_is_401(make_client: ClientFactory) -> None:
    assert make_client().post(DATASETS_URL, json={"name": "x"}).status_code == 401


# ---- list ------------------------------------------------------------------------------------


def test_list_is_empty_at_first(make_client: ClientFactory, database_session: Session) -> None:
    _, headers = headers_for(database_session)
    body = make_client().get(DATASETS_URL, headers=headers).json()
    assert body == {"items": [], "page": {"page_number": 1, "page_size": 50, "total_item_count": 0}}


def test_list_is_newest_first_and_paginated(
    make_client: ClientFactory, database_session: Session
) -> None:
    owner, headers = headers_for(database_session)
    for index in range(5):
        create_dataset(database_session, owner, name=f"set-{index}")
        database_session.commit()
    client = make_client()

    first_page = client.get(DATASETS_URL, params={"page_size": 2}, headers=headers).json()
    second_page = client.get(
        DATASETS_URL, params={"page_size": 2, "page_number": 2}, headers=headers
    ).json()
    last_page = client.get(
        DATASETS_URL, params={"page_size": 2, "page_number": 3}, headers=headers
    ).json()
    beyond = client.get(
        DATASETS_URL, params={"page_size": 2, "page_number": 9}, headers=headers
    ).json()

    assert [d["name"] for d in first_page["items"]] == ["set-4", "set-3"]
    assert [d["name"] for d in second_page["items"]] == ["set-2", "set-1"]
    assert [d["name"] for d in last_page["items"]] == ["set-0"]
    assert beyond["items"] == []
    assert first_page["page"] == {"page_number": 1, "page_size": 2, "total_item_count": 5}


@pytest.mark.parametrize(
    "params", [{"page_size": 0}, {"page_size": 201}, {"page_number": 0}, {"page_size": "many"}]
)
def test_invalid_pagination_is_rejected(
    make_client: ClientFactory, database_session: Session, params: dict[str, object]
) -> None:
    _, headers = headers_for(database_session)
    response = make_client().get(DATASETS_URL, params=params, headers=headers)
    assert response.status_code == 422
    assert response.json()["error_code"] == "VALIDATION_FAILED"


@pytest.mark.parametrize("role", ["admin", "researcher", "viewer"])
def test_every_role_can_list_and_read_datasets_in_the_shared_workspace(
    make_client: ClientFactory, database_session: Session, role: str
) -> None:
    owner, _ = create_user_with_password(database_session)
    dataset = create_dataset(database_session, owner, name="shared")
    database_session.commit()
    _, headers = headers_for(database_session, role)
    client = make_client()

    listed = client.get(DATASETS_URL, headers=headers).json()
    single = client.get(f"{DATASETS_URL}/{dataset.dataset_id}", headers=headers)

    assert [d["name"] for d in listed["items"]] == ["shared"]
    assert single.status_code == 200 and single.json()["dataset_id"] == str(dataset.dataset_id)


def test_reading_an_unknown_dataset_is_404_and_a_malformed_id_is_422(
    make_client: ClientFactory, database_session: Session
) -> None:
    _, headers = headers_for(database_session)
    client = make_client()
    assert client.get(f"{DATASETS_URL}/{uuid.uuid4()}", headers=headers).status_code == 404
    assert client.get(f"{DATASETS_URL}/not-a-uuid", headers=headers).status_code == 422


# ---- delete ----------------------------------------------------------------------------------


def test_owner_can_delete_their_dataset_and_it_is_audited(
    make_client: ClientFactory, database_session: Session
) -> None:
    owner, headers = headers_for(database_session)
    dataset = create_dataset(database_session, owner, name="to-delete")
    database_session.commit()

    response = make_client().delete(f"{DATASETS_URL}/{dataset.dataset_id}", headers=headers)

    assert response.status_code == 204 and response.content == b""
    assert count_datasets(database_session) == 0
    (event,) = audit_events(database_session, "dataset.delete")
    assert event.actor_user_id == owner.user_id
    assert event.details == {"name": "to-delete", "version_number": 1}


def test_admin_can_delete_someone_elses_dataset(
    make_client: ClientFactory, database_session: Session
) -> None:
    owner, _ = create_user_with_password(database_session)
    dataset = create_dataset(database_session, owner)
    database_session.commit()
    _, admin_headers = headers_for(database_session, "admin")
    assert (
        make_client()
        .delete(f"{DATASETS_URL}/{dataset.dataset_id}", headers=admin_headers)
        .status_code
        == 204
    )


def test_another_researcher_cannot_delete_it_and_the_denial_is_audited(
    make_client: ClientFactory, database_session: Session
) -> None:
    owner, _ = create_user_with_password(database_session)
    dataset = create_dataset(database_session, owner)
    database_session.commit()
    intruder, intruder_headers = headers_for(database_session)

    response = make_client().delete(
        f"{DATASETS_URL}/{dataset.dataset_id}", headers=intruder_headers
    )

    assert response.status_code == 403
    assert response.json()["error_code"] == "PERMISSION_DENIED"
    assert count_datasets(database_session) == 1
    (denied,) = audit_events(database_session, "authorization.check")
    assert denied.actor_user_id == intruder.user_id
    assert denied.resource_id == str(dataset.dataset_id)
    assert denied.details == {"reason": "not_owner"}


def test_viewer_cannot_delete(make_client: ClientFactory, database_session: Session) -> None:
    owner, _ = create_user_with_password(database_session)
    dataset = create_dataset(database_session, owner)
    database_session.commit()
    _, viewer_headers = headers_for(database_session, "viewer")
    response = make_client().delete(f"{DATASETS_URL}/{dataset.dataset_id}", headers=viewer_headers)
    assert response.status_code == 403
    assert count_datasets(database_session) == 1


def test_deleting_an_unknown_dataset_is_404(
    make_client: ClientFactory, database_session: Session
) -> None:
    _, headers = headers_for(database_session)
    assert (
        make_client().delete(f"{DATASETS_URL}/{uuid.uuid4()}", headers=headers).status_code == 404
    )


@pytest.mark.parametrize("job_status", ["queued", "running"])
def test_dataset_with_an_active_job_cannot_be_deleted(
    make_client: ClientFactory, database_session: Session, job_status: str
) -> None:
    owner, headers = headers_for(database_session)
    dataset = create_dataset(database_session, owner)
    create_job(database_session, dataset, owner, status=job_status)
    database_session.commit()

    response = make_client().delete(f"{DATASETS_URL}/{dataset.dataset_id}", headers=headers)

    assert response.status_code == 409
    assert response.json()["error_code"] == "DATASET_STATE_CONFLICT"
    assert count_datasets(database_session) == 1


def test_dataset_whose_jobs_all_finished_can_be_deleted(
    make_client: ClientFactory, database_session: Session
) -> None:
    owner, headers = headers_for(database_session)
    dataset = create_dataset(database_session, owner)
    create_job(database_session, dataset, owner, status="succeeded")
    database_session.commit()
    response = make_client().delete(f"{DATASETS_URL}/{dataset.dataset_id}", headers=headers)
    assert response.status_code == 204


# ---- list a dataset's jobs -------------------------------------------------------------------


def test_dataset_jobs_are_listed_newest_first_with_counts(
    make_client: ClientFactory, database_session: Session
) -> None:
    user, headers = headers_for(database_session)
    dataset = create_dataset(database_session, user)
    first = create_job(database_session, dataset, user, status="failed")
    second = create_job(database_session, dataset, user, status="succeeded")
    other_dataset = create_dataset(database_session, user)
    create_job(database_session, other_dataset, user)
    database_session.commit()

    response = make_client().get(f"{DATASETS_URL}/{dataset.dataset_id}/jobs", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["page"]["total_item_count"] == 2
    assert [item["job_id"] for item in body["items"]] == [str(second.job_id), str(first.job_id)]
    assert all(item["dataset_id"] == str(dataset.dataset_id) for item in body["items"])


def test_listing_jobs_of_an_unknown_dataset_is_not_found(
    make_client: ClientFactory, database_session: Session
) -> None:
    _, headers = headers_for(database_session, role="viewer")
    response = make_client().get(f"{DATASETS_URL}/{uuid.uuid4()}/jobs", headers=headers)
    assert response.status_code == 404
    assert response.json()["error_code"] == "RESOURCE_NOT_FOUND"
