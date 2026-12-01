"""All SQL that reads a dataset's accounts and transactions as a temporal multigraph.

Windows are half-open: window_start <= occurred_at < window_end. A missing bound is unbounded.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.orm import Session

from app.graph.models import TemporalEdge
from app.graph.summary import AccountDegree
from app.models import Account, Transaction

_SOURCE = Account.__table__.alias("source_account")
_DESTINATION = Account.__table__.alias("destination_account")


class GraphQueryRepository:
    def __init__(self, database_session: Session) -> None:
        self._database_session = database_session

    # ---- edges -------------------------------------------------------------------------------

    def list_edges_page(
        self,
        dataset_id: uuid.UUID,
        *,
        window_start: datetime | None,
        window_end: datetime | None,
        source_account: str | None,
        destination_account: str | None,
        page_number: int,
        page_size: int,
    ) -> tuple[list[TemporalEdge], int]:
        """One page of edges in (time, transaction id) order, and the total matching edges."""
        statement = _edge_select(dataset_id, window_start, window_end)
        if source_account is not None:
            statement = statement.where(_SOURCE.c.external_account_id == source_account)
        if destination_account is not None:
            statement = statement.where(_DESTINATION.c.external_account_id == destination_account)
        total = self._database_session.scalar(
            select(func.count()).select_from(statement.order_by(None).subquery())
        )
        rows = self._database_session.execute(
            statement.offset((page_number - 1) * page_size).limit(page_size)
        ).all()
        return [_to_edge(row) for row in rows], total or 0

    def load_edges(
        self,
        dataset_id: uuid.UUID,
        *,
        window_start: datetime | None,
        window_end: datetime | None,
        maximum_edges: int,
    ) -> tuple[list[TemporalEdge], bool]:
        """Edges in the window, in (time, transaction id) order, for in-memory algorithms.

        Reads at most maximum_edges + 1 rows. The flag is True when there are more than
        maximum_edges, so the caller can refuse instead of answering from a partial graph.
        """
        statement = _edge_select(dataset_id, window_start, window_end).limit(maximum_edges + 1)
        rows = self._database_session.execute(statement).all()
        return [_to_edge(row) for row in rows[:maximum_edges]], len(rows) > maximum_edges

    # ---- accounts ----------------------------------------------------------------------------

    def account_exists(self, dataset_id: uuid.UUID, external_account_id: str) -> bool:
        statement = select(Account.account_id).where(
            Account.dataset_id == dataset_id, Account.external_account_id == external_account_id
        )
        return self._database_session.scalar(statement.limit(1)) is not None

    def list_account_degrees_page(
        self,
        dataset_id: uuid.UUID,
        *,
        window_start: datetime | None,
        window_end: datetime | None,
        page_number: int,
        page_size: int,
    ) -> tuple[list[AccountDegree], int]:
        """Accounts with at least one transaction in the window, ordered by account id.

        Degrees count only transactions inside the window; parallel edges each count.
        """
        conditions = _window_conditions(dataset_id, window_start, window_end)
        out_degree = (
            select(Transaction.source_account_id.label("account_id"), func.count().label("count"))
            .where(*conditions)
            .group_by(Transaction.source_account_id)
            .subquery("out_degree")
        )
        in_degree = (
            select(
                Transaction.destination_account_id.label("account_id"),
                func.count().label("count"),
            )
            .where(*conditions)
            .group_by(Transaction.destination_account_id)
            .subquery("in_degree")
        )
        active_accounts = (
            select(
                Account.external_account_id,
                func.coalesce(in_degree.c.count, 0).label("in_degree"),
                func.coalesce(out_degree.c.count, 0).label("out_degree"),
            )
            .outerjoin(out_degree, out_degree.c.account_id == Account.account_id)
            .outerjoin(in_degree, in_degree.c.account_id == Account.account_id)
            .where(
                Account.dataset_id == dataset_id,
                out_degree.c.count.is_not(None) | in_degree.c.count.is_not(None),
            )
        )
        total = self._database_session.scalar(
            select(func.count()).select_from(active_accounts.subquery())
        )
        page = (
            active_accounts.order_by(Account.external_account_id)
            .offset((page_number - 1) * page_size)
            .limit(page_size)
        )
        rows = self._database_session.execute(page).all()
        return [AccountDegree(account, int(into), int(out)) for account, into, out in rows], (
            total or 0
        )


def _window_conditions(
    dataset_id: uuid.UUID, window_start: datetime | None, window_end: datetime | None
) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = [Transaction.dataset_id == dataset_id]
    if window_start is not None:
        conditions.append(Transaction.occurred_at >= window_start)
    if window_end is not None:
        conditions.append(Transaction.occurred_at < window_end)
    return conditions


def _edge_select(
    dataset_id: uuid.UUID, window_start: datetime | None, window_end: datetime | None
) -> Select[Any]:
    return (
        select(
            Transaction.source_transaction_id,
            _SOURCE.c.external_account_id,
            _DESTINATION.c.external_account_id,
            Transaction.amount,
            Transaction.currency,
            Transaction.occurred_at,
        )
        .join(_SOURCE, _SOURCE.c.account_id == Transaction.source_account_id)
        .join(_DESTINATION, _DESTINATION.c.account_id == Transaction.destination_account_id)
        .where(*_window_conditions(dataset_id, window_start, window_end))
        .order_by(Transaction.occurred_at, Transaction.source_transaction_id)
    )


def _to_edge(row: Any) -> TemporalEdge:
    transaction_id, source, destination, amount, currency, occurred_at = row
    return TemporalEdge(transaction_id, source, destination, Decimal(amount), currency, occurred_at)
