"""Records security-relevant events. Callers decide when to commit."""

import ipaddress
import uuid
from typing import Any

from app.repositories.audit_log_repository import AuditLogRepository

MAXIMUM_ATTEMPTED_EMAIL_LENGTH = 320


def normalize_ip_address(raw_ip_address: str | None) -> str | None:
    """Return a valid IP address string, or None (e.g. test clients or unix sockets)."""
    if not raw_ip_address:
        return None
    try:
        return str(ipaddress.ip_address(raw_ip_address))
    except ValueError:
        return None


class AuditService:
    """Writes audit events. It never stores passwords, tokens or password hashes."""

    def __init__(self, audit_log_repository: AuditLogRepository) -> None:
        self._audit_log_repository = audit_log_repository

    def record(
        self,
        *,
        action: str,
        outcome: str,
        actor_user_id: uuid.UUID | None = None,
        resource_type: str | None = None,
        resource_id: str | None = None,
        ip_address: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Add one event to the current transaction (the caller commits)."""
        self._audit_log_repository.add(
            action=action,
            outcome=outcome,
            actor_user_id=actor_user_id,
            resource_type=resource_type,
            resource_id=resource_id,
            ip_address=normalize_ip_address(ip_address),
            details=details,
        )

    def record_permission_denied(
        self, *, actor_user_id: uuid.UUID, required_roles: tuple[str, ...], actor_role: str
    ) -> None:
        self.record(
            action="authorization.check",
            outcome="denied",
            actor_user_id=actor_user_id,
            details={"required_roles": list(required_roles), "actor_role": actor_role},
        )
