"""Dataset schemas (contract: DatasetCreateRequest, DatasetResponse, DatasetPage, ColumnMapping)."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_serializer

from app.schemas.common import PageMetadata


class DatasetCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)

    @field_validator("name")
    @classmethod
    def name_must_be_visible_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("name must not be blank")
        if any(ord(character) < 32 or ord(character) == 127 for character in stripped):
            raise ValueError("name must not contain control characters")
        return stripped


class ColumnMappingResponse(BaseModel):
    transaction_id: str
    source_account: str
    destination_account: str
    amount: str
    currency: str
    timestamp: str
    transaction_type: str | None = None

    @model_serializer(mode="wrap")
    def omit_unset_optional_fields(self, handler: Any) -> dict[str, Any]:
        """The contract lists transaction_type as optional: leave it out rather than send null."""
        serialized: dict[str, Any] = handler(self)
        return {key: value for key, value in serialized.items() if value is not None}


class DatasetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    dataset_id: uuid.UUID
    owner_user_id: uuid.UUID
    name: str
    version_number: int
    status: Literal["created", "uploaded", "processing", "ready", "failed"]
    original_file_name: str | None
    source_file_sha256: str | None
    column_mapping: ColumnMappingResponse | None
    created_at: datetime


class DatasetPage(BaseModel):
    items: list[DatasetResponse]
    page: PageMetadata
