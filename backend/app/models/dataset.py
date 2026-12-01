"""Datasets: one uploaded transaction file and its lifecycle."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Text, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, allowed_values_check, created_at_column, primary_key_column

DATASET_STATUSES = ("created", "uploaded", "processing", "ready", "failed")


class Dataset(Base):
    __tablename__ = "datasets"
    __table_args__ = (
        UniqueConstraint(
            "owner_user_id",
            "name",
            "version_number",
            name="uq_datasets_owner_user_id_name_version_number",
        ),
        CheckConstraint("version_number >= 1", name="version_number_positive"),
        CheckConstraint(
            allowed_values_check("status", DATASET_STATUSES), name="status_allowed_values"
        ),
        CheckConstraint(
            "source_file_sha256 IS NULL OR source_file_sha256 ~ '^[0-9a-f]{64}$'",
            name="source_file_sha256_format",
        ),
        Index("ix_datasets_owner_user_id", "owner_user_id"),
    )

    dataset_id: Mapped[uuid.UUID] = primary_key_column()
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.user_id", name="fk_datasets_owner_user_id_users"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="created")
    source_file_sha256: Mapped[str | None] = mapped_column(Text)
    source_file_storage_key: Mapped[str | None] = mapped_column(Text)
    original_file_name: Mapped[str | None] = mapped_column(Text)
    column_mapping: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created_at_column()
