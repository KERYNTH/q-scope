"""Audit log: append-only record of security-relevant actions (DB trigger, ADR-0008)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, Uuid
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, allowed_values_check, created_at_column, primary_key_column

AUDIT_OUTCOMES = ("success", "denied", "failure")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint(
            allowed_values_check("outcome", AUDIT_OUTCOMES), name="outcome_allowed_values"
        ),
        Index("ix_audit_logs_actor_user_id_created_at", "actor_user_id", "created_at"),
        Index("ix_audit_logs_action_outcome_created_at", "action", "outcome", "created_at"),
    )

    audit_log_id: Mapped[uuid.UUID] = primary_key_column()
    # Null for events with no authenticated actor, such as a failed login.
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.user_id", name="fk_audit_logs_actor_user_id_users")
    )
    action: Mapped[str] = mapped_column(Text, nullable=False)
    resource_type: Mapped[str | None] = mapped_column(Text)
    resource_id: Mapped[str | None] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    ip_address: Mapped[str | None] = mapped_column(INET)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created_at_column()
