"""Accounts: the vertices of the transaction graph."""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at_column, primary_key_column


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint(
            "dataset_id",
            "external_account_id",
            name="uq_accounts_dataset_id_external_account_id",
        ),
        # Target of the composite foreign keys in `transactions`: guarantees that a
        # transaction can only reference accounts belonging to the same dataset.
        UniqueConstraint("dataset_id", "account_id", name="uq_accounts_dataset_id_account_id"),
    )

    account_id: Mapped[uuid.UUID] = primary_key_column()
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey(
            "datasets.dataset_id", ondelete="CASCADE", name="fk_accounts_dataset_id_datasets"
        ),
        nullable=False,
    )
    external_account_id: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = created_at_column()
