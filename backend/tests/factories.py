"""Small builders that insert valid rows, so each test states only what it cares about."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from argon2 import PasswordHasher
from sqlalchemy.orm import Session

from app.models import (
    Account,
    AuditLog,
    Dataset,
    Graph,
    ImportValidationError,
    ProcessingJob,
    Transaction,
    User,
)


def unique_text(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def create_user(
    session: Session, *, role: str = "researcher", is_active: bool = True, email: str | None = None
) -> User:
    user = User(
        email=email or f"{unique_text('user')}@example.test",
        password_hash=secrets.token_hex(16),  # opaque stand-in; real hashing arrives in M2b
        role=role,
        is_active=is_active,
    )
    session.add(user)
    session.flush()
    return user


def create_dataset(
    session: Session,
    owner: User,
    *,
    name: str | None = None,
    version_number: int = 1,
    status: str = "created",
) -> Dataset:
    dataset = Dataset(
        owner_user_id=owner.user_id,
        name=name or unique_text("dataset"),
        version_number=version_number,
        status=status,
    )
    session.add(dataset)
    session.flush()
    return dataset


def create_account(
    session: Session, dataset: Dataset, *, external_account_id: str | None = None
) -> Account:
    account = Account(
        dataset_id=dataset.dataset_id,
        external_account_id=external_account_id or unique_text("acct"),
    )
    session.add(account)
    session.flush()
    return account


def create_transaction(
    session: Session,
    dataset: Dataset,
    source_account: Account,
    destination_account: Account,
    **overrides: Any,
) -> Transaction:
    values: dict[str, Any] = {
        "dataset_id": dataset.dataset_id,
        "source_transaction_id": unique_text("tx"),
        "source_account_id": source_account.account_id,
        "destination_account_id": destination_account.account_id,
        "amount": Decimal("10.0000"),
        "currency": "USD",
        "occurred_at": datetime(2020, 1, 1, tzinfo=UTC),
        "original_timestamp_text": "2020-01-01T00:00:00Z",
    }
    values.update(overrides)
    transaction = Transaction(**values)
    session.add(transaction)
    session.flush()
    return transaction


def create_job(
    session: Session, dataset: Dataset, requested_by: User, *, status: str = "queued"
) -> ProcessingJob:
    job = ProcessingJob(
        dataset_id=dataset.dataset_id, requested_by_user_id=requested_by.user_id, status=status
    )
    session.add(job)
    session.flush()
    return job


def create_validation_error(
    session: Session, job: ProcessingJob, **overrides: Any
) -> ImportValidationError:
    values: dict[str, Any] = {
        "job_id": job.job_id,
        "sequence_number": 1,
        "row_number": 2,
        "field_name": "amount",
        "error_code": "INVALID_DECIMAL",
        "message": "amount is not a decimal number",
        "offending_value": "abc",
    }
    values.update(overrides)
    validation_error = ImportValidationError(**values)
    session.add(validation_error)
    session.flush()
    return validation_error


def create_graph(
    session: Session, dataset: Dataset, *, version_number: int = 1, **overrides: Any
) -> Graph:
    values: dict[str, Any] = {
        "dataset_id": dataset.dataset_id,
        "version_number": version_number,
        "construction_config": {"edge_model": "event"},
        "node_count": 0,
        "edge_count": 0,
    }
    values.update(overrides)
    graph = Graph(**values)
    session.add(graph)
    session.flush()
    return graph


def create_audit_log(session: Session, **overrides: Any) -> AuditLog:
    values: dict[str, Any] = {"action": "test.event", "outcome": "success"}
    values.update(overrides)
    audit_log = AuditLog(**values)
    session.add(audit_log)
    session.flush()
    return audit_log


def sha256_hex_of(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


# Deliberately cheap argon2 settings: tests create hundreds of users and do not need the real
# cost. Checking a password reads its parameters from the hash, so login still works; the
# production hashing code is exercised directly in tests/unit/test_security.py.
_FAST_TEST_HASHER = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)


def create_user_with_password(
    session: Session, *, role: str = "researcher", is_active: bool = True
) -> tuple[User, str]:
    """Insert and commit a user whose real argon2 hash matches a freshly generated password."""
    generated_password = secrets.token_urlsafe(18)
    user = User(
        email=f"{unique_text('person')}@example.com",
        password_hash=_FAST_TEST_HASHER.hash(generated_password),
        role=role,
        is_active=is_active,
    )
    session.add(user)
    session.commit()
    return user, generated_password
