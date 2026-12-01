"""Authentication schemas (contract: LoginRequest, LoginResponse, UserResponse)."""

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=320)
    password: SecretStr = Field(min_length=1, max_length=1024)


class LoginResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - OAuth token type label, not a secret
    expires_in_seconds: int


class UserResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    role: Literal["admin", "researcher", "viewer"]
