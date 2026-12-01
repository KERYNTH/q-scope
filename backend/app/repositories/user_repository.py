"""All SQL for users."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User


class UserRepository:
    def __init__(self, database_session: Session) -> None:
        self._database_session = database_session

    def find_by_email(self, email: str) -> User | None:
        """Case-insensitive lookup (the column type is citext)."""
        return self._database_session.scalar(select(User).where(User.email == email))

    def find_by_id(self, user_id: uuid.UUID) -> User | None:
        return self._database_session.get(User, user_id)

    def add(self, *, email: str, password_hash: str, role: str) -> User:
        user = User(email=email, password_hash=password_hash, role=role)
        self._database_session.add(user)
        self._database_session.flush()
        return user
