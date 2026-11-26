"""Database connectivity check."""

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session


class HealthRepository:
    """Owns the SQL used to verify database connectivity."""

    def __init__(self, database_session: Session) -> None:
        self._database_session = database_session

    def is_database_reachable(self) -> bool:
        """Return True if a trivial query succeeds; False on a database error."""
        try:
            self._database_session.execute(text("SELECT 1"))
        except SQLAlchemyError:
            return False
        return True
