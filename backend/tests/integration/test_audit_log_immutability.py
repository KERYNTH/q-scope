"""audit_logs is append-only: the database itself refuses UPDATE, DELETE and TRUNCATE."""

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import AuditLog
from tests.factories import create_audit_log, create_user
from tests.integration.conftest import expect_database_rejection


def test_audit_events_can_be_appended_with_or_without_an_actor(database_session: Session) -> None:
    actor = create_user(database_session)
    create_audit_log(database_session, actor_user_id=actor.user_id, action="dataset.upload")
    create_audit_log(
        database_session,
        action="user.login",
        outcome="failure",
        details={"reason": "bad credentials"},
    )
    assert database_session.scalar(select(func.count()).select_from(AuditLog)) == 2


def test_audit_outcome_must_be_known(database_session: Session) -> None:
    with expect_database_rejection(database_session):
        create_audit_log(database_session, outcome="maybe")


def test_audit_events_cannot_be_updated(database_session: Session) -> None:
    event = create_audit_log(database_session)
    with expect_database_rejection(database_session):
        database_session.execute(
            text("UPDATE audit_logs SET action = 'tampered' WHERE audit_log_id = :id"),
            {"id": event.audit_log_id},
        )


def test_audit_events_cannot_be_deleted(database_session: Session) -> None:
    create_audit_log(database_session)
    with expect_database_rejection(database_session):
        database_session.execute(text("DELETE FROM audit_logs"))


def test_audit_log_cannot_be_truncated(database_session: Session) -> None:
    create_audit_log(database_session)
    with expect_database_rejection(database_session):
        database_session.execute(text("TRUNCATE audit_logs"))


@pytest.mark.parametrize(
    "statement", ["UPDATE audit_logs SET outcome = 'success'", "DELETE FROM audit_logs"]
)
def test_rejected_modification_leaves_existing_rows_intact(
    database_session: Session, statement: str
) -> None:
    create_audit_log(database_session, outcome="failure")
    database_session.commit()
    with expect_database_rejection(database_session):
        database_session.execute(text(statement))
    assert database_session.scalar(select(AuditLog.outcome)) == "failure"
