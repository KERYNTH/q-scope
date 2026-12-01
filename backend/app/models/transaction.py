"""Transactions: the directed, timestamped edges of the transaction graph."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at_column, primary_key_column


class Transaction(Base):
    """One event e = (u, v, a, t, c). Amounts are exact decimals and never floats."""

    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint(
            "dataset_id",
            "source_transaction_id",
            name="uq_transactions_dataset_id_source_transaction_id",
        ),
        # Composite foreign keys keep both endpoints inside the transaction's own dataset.
        ForeignKeyConstraint(
            ["dataset_id", "source_account_id"],
            ["accounts.dataset_id", "accounts.account_id"],
            name="fk_transactions_dataset_id_source_account_id_accounts",
        ),
        ForeignKeyConstraint(
            ["dataset_id", "destination_account_id"],
            ["accounts.dataset_id", "accounts.account_id"],
            name="fk_transactions_dataset_id_destination_account_id_accounts",
        ),
        ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.dataset_id"],
            ondelete="CASCADE",
            name="fk_transactions_dataset_id_datasets",
        ),
        CheckConstraint("amount >= 0", name="amount_non_negative"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_format"),
        Index("ix_transactions_dataset_id_occurred_at", "dataset_id", "occurred_at"),
        Index("ix_transactions_dataset_id_source_account_id", "dataset_id", "source_account_id"),
        Index(
            "ix_transactions_dataset_id_destination_account_id",
            "dataset_id",
            "destination_account_id",
        ),
    )

    transaction_id: Mapped[uuid.UUID] = primary_key_column()
    dataset_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_transaction_id: Mapped[str] = mapped_column(Text, nullable=False)
    source_account_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    destination_account_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    currency: Mapped[str] = mapped_column(Text, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    original_timestamp_text: Mapped[str] = mapped_column(Text, nullable=False)
    transaction_type: Mapped[str | None] = mapped_column(Text)
    extra_attributes: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created_at_column()
