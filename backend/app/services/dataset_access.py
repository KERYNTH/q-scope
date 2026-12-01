"""Who may change a dataset. One policy, used by every service that modifies datasets.

Shared workspace (open question U5): everyone authenticated can read; admins and researchers
can create; changing an existing dataset additionally needs to be its owner or an admin.
"""

from sqlalchemy.orm import Session

from app.core.errors import ApplicationError, ErrorCode
from app.models import Dataset
from app.services.audit_service import AuditService
from app.services.authentication_service import AuthenticatedUser

WRITER_ROLES = ("admin", "researcher")


class DatasetAccessPolicy:
    def __init__(self, database_session: Session, audit_service: AuditService) -> None:
        self._database_session = database_session
        self._audit_service = audit_service

    @staticmethod
    def require_writer_role(user: AuthenticatedUser) -> None:
        if user.role not in WRITER_ROLES:
            raise ApplicationError(
                403, ErrorCode.PERMISSION_DENIED, "You do not have permission to do this"
            )

    def require_owner_or_admin(
        self, user: AuthenticatedUser, dataset: Dataset, ip_address: str | None
    ) -> None:
        """Allow admins and the owner. Anyone else is refused (403) and the attempt is audited."""
        if user.role == "admin" or dataset.owner_user_id == user.user_id:
            return
        self._audit_service.record(
            action="authorization.check",
            outcome="denied",
            actor_user_id=user.user_id,
            resource_type="dataset",
            resource_id=str(dataset.dataset_id),
            ip_address=ip_address,
            details={"reason": "not_owner"},
        )
        self._database_session.commit()
        raise ApplicationError(
            403,
            ErrorCode.PERMISSION_DENIED,
            "Only the dataset owner or an admin can change this dataset",
        )
