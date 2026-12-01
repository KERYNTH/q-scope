"""All SQL for the accounts and transactions created by an import.

Inserts use ON CONFLICT DO NOTHING on the natural keys, so importing the same dataset again
adds nothing and cannot create duplicates (idempotency is enforced by the database itself).
"""

import uuid
from collections.abc import Collection, Sequence

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.orm import Session

from app.ingestion.records import TransactionRecord
from app.models import Account, Transaction

LOOKUP_CHUNK_SIZE = 10_000


class ImportedDataRepository:
    def __init__(self, database_session: Session) -> None:
        self._database_session = database_session

    def insert_accounts(self, dataset_id: uuid.UUID, external_account_ids: Collection[str]) -> None:
        if not external_account_ids:
            return
        rows = [
            {"dataset_id": dataset_id, "external_account_id": external_id}
            for external_id in external_account_ids
        ]
        statement = postgresql_insert(Account).on_conflict_do_nothing(
            constraint="uq_accounts_dataset_id_external_account_id"
        )
        self._database_session.execute(statement, rows)

    def find_account_ids(
        self, dataset_id: uuid.UUID, external_account_ids: Collection[str]
    ) -> dict[str, uuid.UUID]:
        """Map external account id -> internal id for the given accounts."""
        found: dict[str, uuid.UUID] = {}
        external_list = list(external_account_ids)
        for start in range(0, len(external_list), LOOKUP_CHUNK_SIZE):
            chunk = external_list[start : start + LOOKUP_CHUNK_SIZE]
            statement = select(Account.external_account_id, Account.account_id).where(
                Account.dataset_id == dataset_id, Account.external_account_id.in_(chunk)
            )
            found.update(dict(self._database_session.execute(statement).all()))
        return found

    def insert_transactions(
        self,
        dataset_id: uuid.UUID,
        records: Sequence[TransactionRecord],
        account_ids: dict[str, uuid.UUID],
    ) -> None:
        if not records:
            return
        rows = [
            {
                "dataset_id": dataset_id,
                "source_transaction_id": record.source_transaction_id,
                "source_account_id": account_ids[record.source_account],
                "destination_account_id": account_ids[record.destination_account],
                "amount": record.amount,
                "currency": record.currency,
                "occurred_at": record.occurred_at,
                "original_timestamp_text": record.original_timestamp_text,
                "transaction_type": record.transaction_type,
                "extra_attributes": record.extra_attributes,
            }
            for record in records
        ]
        statement = postgresql_insert(Transaction).on_conflict_do_nothing(
            constraint="uq_transactions_dataset_id_source_transaction_id"
        )
        self._database_session.execute(statement, rows)

    def count_accounts(self, dataset_id: uuid.UUID) -> int:
        statement = (
            select(func.count()).select_from(Account).where(Account.dataset_id == dataset_id)
        )
        return self._database_session.scalar(statement) or 0

    def count_transactions(self, dataset_id: uuid.UUID) -> int:
        statement = (
            select(func.count())
            .select_from(Transaction)
            .where(Transaction.dataset_id == dataset_id)
        )
        return self._database_session.scalar(statement) or 0
