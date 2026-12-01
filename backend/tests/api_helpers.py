"""Small helpers for calling the API in tests."""

import uuid
from datetime import datetime

from app.core.config import get_settings
from app.core.security import create_access_token


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def token_for(user_id: uuid.UUID, *, issued_at: datetime | None = None) -> str:
    return create_access_token(user_id, get_settings(), issued_at=issued_at).token
