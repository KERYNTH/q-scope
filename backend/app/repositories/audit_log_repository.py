"""All SQL for the append-only audit log."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog

LOGIN_ACTION = "user.login"
ATTEMPTED_EMAIL_DETAIL_KEY = "attempted_email"


class AuditLogRepository:
    def __init__(self, database_session: Session) -> None:
        self._database_session = database_session

    def add(
        self,
        *,
        action: str,
        outcome: str,
        actor_user_id: uuid.UUID | None = None,
        resource_type: str | None = None,
        resource_id: str | None = None,
        ip_address: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditLog:
        event = AuditLog(
            action=action,
            outcome=outcome,
            actor_user_id=actor_user_id,
            resource_type=resource_type,
            resource_id=resource_id,
            ip_address=ip_address,
            details=details,
        )
        self._database_session.add(event)
        self._database_session.flush()
        return event

    def count_failed_logins_for_email(self, normalized_email: str, since: datetime) -> int:
        statement = (
            select(func.count())
            .select_from(AuditLog)
            .where(
                AuditLog.action == LOGIN_ACTION,
                AuditLog.outcome == "failure",
                AuditLog.created_at >= since,
                AuditLog.details.op("->>")(ATTEMPTED_EMAIL_DETAIL_KEY) == normalized_email,
            )
        )
        return self._database_session.scalar(statement) or 0

    def count_failed_logins_for_ip_address(self, ip_address: str, since: datetime) -> int:
        statement = (
            select(func.count())
            .select_from(AuditLog)
            .where(
                AuditLog.action == LOGIN_ACTION,
                AuditLog.outcome == "failure",
                AuditLog.created_at >= since,
                AuditLog.ip_address == ip_address,
            )
        )
        return self._database_session.scalar(statement) or 0
