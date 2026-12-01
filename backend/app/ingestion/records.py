"""Plain data carried between the ingestion steps. No framework imports."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class TransactionRecord:
    """One accepted transaction event e = (u, v, a, t, c) plus its provenance."""

    row_number: int
    source_transaction_id: str
    source_account: str
    destination_account: str
    amount: Decimal
    currency: str
    occurred_at: datetime  # timezone-aware, UTC
    original_timestamp_text: str
    transaction_type: str | None
    extra_attributes: dict[str, str | None] | None


@dataclass(frozen=True, slots=True)
class ImportValidationIssue:
    """One reason a row was rejected. A row can have several."""

    row_number: int
    field_name: str
    error_code: str
    message: str
    offending_value: str | None
