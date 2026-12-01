"""Every business rule that the data model puts in the database is enforced by the database."""

from decimal import Decimal

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DataError
from sqlalchemy.orm import Session

from app.models import (
    Account,
    Dataset,
    Graph,
    ImportValidationError,
    ProcessingJob,
    Transaction,
    User,
)
from tests.factories import (
    create_account,
    create_dataset,
    create_graph,
    create_job,
    create_transaction,
    create_user,
    create_validation_error,
    sha256_hex_of,
    unique_text,
)
from tests.integration.conftest import expect_database_rejection


def count_rows(session: Session, model: type) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0


# ---- users -----------------------------------------------------------------------------------


def test_user_email_is_unique_ignoring_case(database_session: Session) -> None:
    create_user(database_session, email="Researcher@Example.test")
    with expect_database_rejection(database_session):
        database_session.add(
            User(email="researcher@example.test", password_hash=unique_text("h"), role="viewer")
        )


@pytest.mark.parametrize("invalid_role", ["owner", "ADMIN", ""])
def test_user_role_must_be_a_known_role(database_session: Session, invalid_role: str) -> None:
    with expect_database_rejection(database_session):
        database_session.add(
            User(
                email=f"{unique_text('u')}@example.test",
                password_hash=unique_text("h"),
                role=invalid_role,
            )
        )


def test_user_is_active_by_default(database_session: Session) -> None:
    user = User(
        email=f"{unique_text('u')}@example.test", password_hash=unique_text("h"), role="viewer"
    )
    database_session.add(user)
    database_session.flush()
    database_session.refresh(user)
    assert user.is_active is True
    assert user.created_at is not None


# ---- datasets --------------------------------------------------------------------------------


def test_dataset_status_must_be_known(database_session: Session) -> None:
    owner = create_user(database_session)
    with expect_database_rejection(database_session):
        create_dataset(database_session, owner, status="archived")


def test_dataset_version_must_be_positive(database_session: Session) -> None:
    owner = create_user(database_session)
    with expect_database_rejection(database_session):
        create_dataset(database_session, owner, version_number=0)


def test_dataset_name_and_version_are_unique_per_owner(database_session: Session) -> None:
    owner = create_user(database_session)
    create_dataset(database_session, owner, name="payments", version_number=1)
    with expect_database_rejection(database_session):
        create_dataset(database_session, owner, name="payments", version_number=1)


def test_same_dataset_name_is_allowed_for_different_owners_and_versions(
    database_session: Session,
) -> None:
    first_owner, second_owner = create_user(database_session), create_user(database_session)
    create_dataset(database_session, first_owner, name="payments", version_number=1)
    create_dataset(database_session, first_owner, name="payments", version_number=2)
    create_dataset(database_session, second_owner, name="payments", version_number=1)
    assert count_rows(database_session, Dataset) == 3


def test_dataset_checksum_must_be_lowercase_hex_sha256(database_session: Session) -> None:
    owner = create_user(database_session)
    dataset = create_dataset(database_session, owner)
    dataset.source_file_sha256 = sha256_hex_of(b"content")
    database_session.flush()  # a valid checksum is accepted
    dataset.source_file_sha256 = "NOT-A-CHECKSUM"
    with expect_database_rejection(database_session):
        pass


def test_dataset_requires_an_existing_owner(database_session: Session) -> None:
    from uuid import uuid4

    with expect_database_rejection(database_session):
        database_session.add(Dataset(owner_user_id=uuid4(), name="orphan", version_number=1))


# ---- accounts --------------------------------------------------------------------------------


def test_account_external_id_is_unique_within_a_dataset(database_session: Session) -> None:
    dataset = create_dataset(database_session, create_user(database_session))
    create_account(database_session, dataset, external_account_id="A-1")
    with expect_database_rejection(database_session):
        create_account(database_session, dataset, external_account_id="A-1")


def test_account_external_id_may_repeat_across_datasets(database_session: Session) -> None:
    owner = create_user(database_session)
    create_account(
        database_session, create_dataset(database_session, owner), external_account_id="A-1"
    )
    create_account(
        database_session, create_dataset(database_session, owner), external_account_id="A-1"
    )
    assert count_rows(database_session, Account) == 2


# ---- transactions ----------------------------------------------------------------------------


def make_two_accounts(session: Session) -> tuple[Dataset, Account, Account]:
    dataset = create_dataset(session, create_user(session))
    return dataset, create_account(session, dataset), create_account(session, dataset)


def test_transaction_rejects_negative_amount(database_session: Session) -> None:
    dataset, source, destination = make_two_accounts(database_session)
    with expect_database_rejection(database_session):
        create_transaction(
            database_session, dataset, source, destination, amount=Decimal("-0.0001")
        )


def test_transaction_accepts_zero_amount(database_session: Session) -> None:
    dataset, source, destination = make_two_accounts(database_session)
    create_transaction(database_session, dataset, source, destination, amount=Decimal("0"))
    assert count_rows(database_session, Transaction) == 1


@pytest.mark.parametrize("amount", [Decimal("0.0001"), Decimal("1234567890123456.0001")])
def test_transaction_amount_is_stored_exactly(database_session: Session, amount: Decimal) -> None:
    dataset, source, destination = make_two_accounts(database_session)
    transaction = create_transaction(database_session, dataset, source, destination, amount=amount)
    database_session.expire(transaction)
    assert transaction.amount == amount


def test_transaction_amount_beyond_sixteen_integer_digits_is_rejected(
    database_session: Session,
) -> None:
    dataset, source, destination = make_two_accounts(database_session)
    with pytest.raises(DataError):
        create_transaction(
            database_session, dataset, source, destination, amount=Decimal("12345678901234567.0")
        )
    database_session.rollback()


@pytest.mark.parametrize("currency", ["usd", "US", "USDX", "U5D", ""])
def test_transaction_currency_must_be_three_uppercase_letters(
    database_session: Session, currency: str
) -> None:
    dataset, source, destination = make_two_accounts(database_session)
    with expect_database_rejection(database_session):
        create_transaction(database_session, dataset, source, destination, currency=currency)


def test_source_transaction_id_is_unique_within_a_dataset(database_session: Session) -> None:
    dataset, source, destination = make_two_accounts(database_session)
    create_transaction(database_session, dataset, source, destination, source_transaction_id="T1")
    with expect_database_rejection(database_session):
        create_transaction(
            database_session, dataset, source, destination, source_transaction_id="T1"
        )


def test_source_transaction_id_may_repeat_across_datasets(database_session: Session) -> None:
    for _ in range(2):
        dataset, source, destination = make_two_accounts(database_session)
        create_transaction(
            database_session, dataset, source, destination, source_transaction_id="T1"
        )
    assert count_rows(database_session, Transaction) == 2


def test_parallel_transactions_between_the_same_accounts_are_allowed(
    database_session: Session,
) -> None:
    dataset, source, destination = make_two_accounts(database_session)
    for index in range(3):
        create_transaction(
            database_session, dataset, source, destination, source_transaction_id=f"T{index}"
        )
    assert count_rows(database_session, Transaction) == 3


def test_transaction_cannot_reference_an_account_from_another_dataset(
    database_session: Session,
) -> None:
    dataset_a, source_a, _ = make_two_accounts(database_session)
    _, _, destination_b = make_two_accounts(database_session)
    with expect_database_rejection(database_session):
        create_transaction(database_session, dataset_a, source_a, destination_b)


# ---- processing jobs -------------------------------------------------------------------------


def test_job_status_must_be_known(database_session: Session) -> None:
    user = create_user(database_session)
    dataset = create_dataset(database_session, user)
    with expect_database_rejection(database_session):
        create_job(database_session, dataset, user, status="paused")


def test_job_type_must_be_known(database_session: Session) -> None:
    user = create_user(database_session)
    dataset = create_dataset(database_session, user)
    with expect_database_rejection(database_session):
        database_session.add(
            ProcessingJob(
                dataset_id=dataset.dataset_id, requested_by_user_id=user.user_id, job_type="other"
            )
        )


def test_only_one_queued_or_running_job_per_dataset(database_session: Session) -> None:
    user = create_user(database_session)
    dataset = create_dataset(database_session, user)
    create_job(database_session, dataset, user, status="queued")
    with expect_database_rejection(database_session):
        create_job(database_session, dataset, user, status="running")


def test_new_job_is_allowed_after_previous_one_finishes(database_session: Session) -> None:
    user = create_user(database_session)
    dataset = create_dataset(database_session, user)
    first = create_job(database_session, dataset, user, status="queued")
    first.status = "succeeded"
    database_session.flush()
    create_job(database_session, dataset, user, status="queued")
    create_job(database_session, create_dataset(database_session, user), user, status="running")
    assert count_rows(database_session, ProcessingJob) == 3


def test_job_counts_cannot_be_negative(database_session: Session) -> None:
    user = create_user(database_session)
    job = create_job(
        database_session, create_dataset(database_session, user), user, status="succeeded"
    )
    job.accepted_transaction_count = -1
    with expect_database_rejection(database_session):
        pass


# ---- import validation errors ----------------------------------------------------------------


def test_validation_error_code_must_be_known(database_session: Session) -> None:
    user = create_user(database_session)
    job = create_job(database_session, create_dataset(database_session, user), user)
    with expect_database_rejection(database_session):
        create_validation_error(database_session, job, error_code="SOMETHING_ELSE")


def test_validation_error_offending_value_is_limited_to_200_characters(
    database_session: Session,
) -> None:
    user = create_user(database_session)
    job = create_job(database_session, create_dataset(database_session, user), user)
    create_validation_error(database_session, job, offending_value="x" * 200)
    with expect_database_rejection(database_session):
        create_validation_error(database_session, job, offending_value="x" * 201)


# ---- graphs ----------------------------------------------------------------------------------


def test_graph_version_is_unique_per_dataset(database_session: Session) -> None:
    dataset = create_dataset(database_session, create_user(database_session))
    create_graph(database_session, dataset, version_number=1)
    create_graph(database_session, dataset, version_number=2)
    with expect_database_rejection(database_session):
        create_graph(database_session, dataset, version_number=2)


@pytest.mark.parametrize(
    "overrides", [{"node_count": -1}, {"edge_count": -1}, {"version_number": 0}]
)
def test_graph_counts_and_version_are_validated(
    database_session: Session, overrides: dict[str, int]
) -> None:
    dataset = create_dataset(database_session, create_user(database_session))
    with expect_database_rejection(database_session):
        create_graph(database_session, dataset, **{"version_number": 1, **overrides})


# ---- cascade behaviour -----------------------------------------------------------------------


def test_deleting_a_dataset_removes_everything_derived_from_it(database_session: Session) -> None:
    user = create_user(database_session)
    dataset = create_dataset(database_session, user)
    source, destination = (
        create_account(database_session, dataset),
        create_account(database_session, dataset),
    )
    create_transaction(database_session, dataset, source, destination)
    job = create_job(database_session, dataset, user, status="succeeded")
    create_validation_error(database_session, job)
    create_graph(database_session, dataset, built_by_job_id=job.job_id)

    database_session.execute(
        text("DELETE FROM datasets WHERE dataset_id = :id"), {"id": dataset.dataset_id}
    )
    database_session.flush()

    for model in (Account, Transaction, ProcessingJob, ImportValidationError, Graph):
        assert count_rows(database_session, model) == 0, model.__name__
    assert count_rows(database_session, User) == 1
