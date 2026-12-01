"""Read-only graph use cases: browse a graph's records, edges, accounts and neighbourhoods.

Anyone authenticated may read graphs (shared workspace, open question U5). Bounded questions are
answered by SQL; questions that need an algorithm load only the edges inside the requested window
into memory, and are refused when that would exceed `max_edges_loaded_for_analysis`.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from app.core.config import Settings
from app.core.errors import ApplicationError, ErrorCode
from app.graph.activity import ActivityBucket
from app.graph.models import (
    ActivityBucketSize,
    InvalidTimeWindowError,
    Ordering,
    PathKind,
    TemporalEdge,
)
from app.graph.paths import PathSearchResult, find_time_respecting_paths
from app.graph.reachability import compute_temporal_reachability
from app.graph.subgraph import Neighbourhood, extract_neighbourhood
from app.graph.summary import AccountDegree, GraphSummary, compute_account_degrees
from app.graph.summary import compute_graph_summary as compute_summary
from app.graph.windows import filter_transactions_by_time_window
from app.models import Graph
from app.repositories.graph_query_repository import GraphQueryRepository
from app.repositories.graph_repository import GraphRepository


@dataclass(frozen=True, slots=True)
class SubgraphView:
    degrees: list[AccountDegree]  # degrees inside the returned subgraph
    edges: list[TemporalEdge]
    is_truncated: bool


MAXIMUM_ACTIVITY_BUCKETS = 5000


@dataclass(frozen=True, slots=True)
class TemporalView:
    edge_count_in_window: int  # every transaction in the window
    edges: list[TemporalEdge]  # the first maximum_edges_returned, in time order
    activity_buckets: list[ActivityBucket]  # cover the whole window
    is_truncated: bool  # edges holds fewer than edge_count_in_window


@dataclass(frozen=True, slots=True)
class ReachableAccount:
    external_account_id: str
    earliest_arrival_at: datetime | None  # None for the source itself


@dataclass(frozen=True, slots=True)
class ReachabilityView:
    accounts: list[ReachableAccount]
    is_truncated: bool


class GraphQueryService:
    def __init__(
        self,
        graph_repository: GraphRepository,
        graph_query_repository: GraphQueryRepository,
        settings: Settings,
    ) -> None:
        self._graph_repository = graph_repository
        self._graph_query_repository = graph_query_repository
        self._settings = settings

    # ---- graph records -----------------------------------------------------------------------

    def list_graphs(
        self, *, dataset_id: uuid.UUID | None, page_number: int, page_size: int
    ) -> tuple[list[Graph], int]:
        return self._graph_repository.list_page(
            dataset_id=dataset_id, page_number=page_number, page_size=page_size
        )

    def get_graph(self, graph_id: uuid.UUID) -> Graph:
        graph = self._graph_repository.find_by_id(graph_id)
        if graph is None:
            raise ApplicationError(404, ErrorCode.RESOURCE_NOT_FOUND, "Graph not found")
        return graph

    # ---- statistics --------------------------------------------------------------------------

    def get_summary(self, graph_id: uuid.UUID) -> GraphSummary:
        graph = self.get_graph(graph_id)
        edges = self._load_edges_or_refuse(graph, None, None)
        return compute_summary(edges)

    # ---- bounded reads (SQL) -----------------------------------------------------------------

    def list_nodes(
        self,
        graph_id: uuid.UUID,
        *,
        window_start: datetime | None,
        window_end: datetime | None,
        page_number: int,
        page_size: int,
    ) -> tuple[list[AccountDegree], int]:
        graph = self.get_graph(graph_id)
        _check_window(window_start, window_end)
        return self._graph_query_repository.list_account_degrees_page(
            graph.dataset_id,
            window_start=window_start,
            window_end=window_end,
            page_number=page_number,
            page_size=page_size,
        )

    def list_edges(
        self,
        graph_id: uuid.UUID,
        *,
        window_start: datetime | None,
        window_end: datetime | None,
        source_account: str | None,
        destination_account: str | None,
        page_number: int,
        page_size: int,
    ) -> tuple[list[TemporalEdge], int]:
        graph = self.get_graph(graph_id)
        _check_window(window_start, window_end)
        return self._graph_query_repository.list_edges_page(
            graph.dataset_id,
            window_start=window_start,
            window_end=window_end,
            source_account=source_account,
            destination_account=destination_account,
            page_number=page_number,
            page_size=page_size,
        )

    # ---- neighbourhood (in memory, bounded) --------------------------------------------------

    def get_subgraph(
        self,
        graph_id: uuid.UUID,
        *,
        center_account: str,
        hop_count: int,
        maximum_nodes_returned: int,
        window_start: datetime | None,
        window_end: datetime | None,
    ) -> SubgraphView:
        graph = self.get_graph(graph_id)
        _check_window(window_start, window_end)
        if not self._graph_query_repository.account_exists(graph.dataset_id, center_account):
            raise ApplicationError(404, ErrorCode.RESOURCE_NOT_FOUND, "Account not found")
        edges = self._load_edges_or_refuse(graph, window_start, window_end)
        neighbourhood: Neighbourhood = extract_neighbourhood(
            edges,
            center_account,
            hop_count=hop_count,
            maximum_nodes_returned=maximum_nodes_returned,
        )
        # Every selected account is returned, also one with no edge inside the subgraph.
        degree_by_account = {
            degree.external_account_id: degree
            for degree in compute_account_degrees(neighbourhood.edges)
        }
        return SubgraphView(
            degrees=[
                degree_by_account.get(account, AccountDegree(account, 0, 0))
                for account in neighbourhood.accounts
            ],
            edges=list(neighbourhood.edges),
            is_truncated=neighbourhood.is_truncated,
        )

    # ---- time-aware questions ----------------------------------------------------------------

    def get_temporal_view(
        self,
        graph_id: uuid.UUID,
        *,
        window_start: datetime,
        window_end: datetime,
        bucket_size: ActivityBucketSize,
        maximum_edges_returned: int,
    ) -> TemporalView:
        """The window's transactions (first page only) and its activity over time, all in SQL."""
        graph = self.get_graph(graph_id)
        _check_window(window_start, window_end)
        bucket_count = self._graph_query_repository.count_activity_buckets(
            graph.dataset_id,
            window_start=window_start,
            window_end=window_end,
            bucket_size=bucket_size,
        )
        if bucket_count > MAXIMUM_ACTIVITY_BUCKETS:
            raise ApplicationError(
                422,
                ErrorCode.QUERY_LIMIT_EXCEEDED,
                "Too many activity buckets for this query",
                detail=(
                    f"The window needs {bucket_count} {bucket_size.value} buckets (limit "
                    f"{MAXIMUM_ACTIVITY_BUCKETS}). Choose a larger bucket or a shorter window."
                ),
            )
        edges, total = self._graph_query_repository.list_edges_page(
            graph.dataset_id,
            window_start=window_start,
            window_end=window_end,
            source_account=None,
            destination_account=None,
            page_number=1,
            page_size=maximum_edges_returned,
        )
        buckets = self._graph_query_repository.list_activity_buckets(
            graph.dataset_id,
            window_start=window_start,
            window_end=window_end,
            bucket_size=bucket_size,
        )
        return TemporalView(
            edge_count_in_window=total,
            edges=edges,
            activity_buckets=buckets,
            is_truncated=total > len(edges),
        )

    def get_reachability(
        self,
        graph_id: uuid.UUID,
        *,
        source_account: str,
        ordering: Ordering,
        window_start: datetime | None,
        window_end: datetime | None,
        maximum_accounts_returned: int,
    ) -> ReachabilityView:
        """Accounts reachable from the source by a time-respecting path, earliest arrival first."""
        graph = self.get_graph(graph_id)
        _check_window(window_start, window_end)
        self._require_account(graph, source_account)
        edges = self._load_edges_or_refuse(graph, window_start, window_end)
        arrivals = compute_temporal_reachability(edges, source_account, ordering)
        reached_after_start = sorted(
            (arrival, account) for account, arrival in arrivals.items() if arrival is not None
        )
        ordered = [
            ReachableAccount(source_account, None),
            *(ReachableAccount(account, arrival) for arrival, account in reached_after_start),
        ]
        return ReachabilityView(
            accounts=ordered[:maximum_accounts_returned],
            is_truncated=len(ordered) > maximum_accounts_returned,
        )

    def find_paths(
        self,
        graph_id: uuid.UUID,
        *,
        from_account: str,
        to_account: str,
        ordering: Ordering | None,
        path_kind: PathKind,
        maximum_hops: int,
        maximum_paths_returned: int,
        window_start: datetime | None,
        window_end: datetime | None,
    ) -> PathSearchResult:
        """Paths between two accounts. `ordering=None` ignores time (a static path)."""
        graph = self.get_graph(graph_id)
        _check_window(window_start, window_end)
        if from_account == to_account:
            raise ApplicationError(
                422,
                ErrorCode.VALIDATION_FAILED,
                "from_account and to_account must differ",
                invalid_fields=[
                    {"field_name": "to_account", "message": "Must differ from from_account"}
                ],
            )
        self._require_account(graph, from_account)
        self._require_account(graph, to_account)
        edges = self._load_edges_or_refuse(graph, window_start, window_end)
        return find_time_respecting_paths(
            edges,
            from_account,
            to_account,
            ordering=ordering,
            path_kind=path_kind,
            maximum_hops=maximum_hops,
            maximum_paths_returned=maximum_paths_returned,
        )

    # ---- helpers -----------------------------------------------------------------------------

    def _require_account(self, graph: Graph, external_account_id: str) -> None:
        if not self._graph_query_repository.account_exists(graph.dataset_id, external_account_id):
            raise ApplicationError(404, ErrorCode.RESOURCE_NOT_FOUND, "Account not found")

    def _load_edges_or_refuse(
        self, graph: Graph, window_start: datetime | None, window_end: datetime | None
    ) -> list[TemporalEdge]:
        limit = self._settings.max_edges_loaded_for_analysis
        edges, is_over_limit = self._graph_query_repository.load_edges(
            graph.dataset_id,
            window_start=window_start,
            window_end=window_end,
            maximum_edges=limit,
        )
        if is_over_limit:
            raise ApplicationError(
                422,
                ErrorCode.QUERY_LIMIT_EXCEEDED,
                "Too many transactions for this query",
                detail=(
                    f"The selection holds more than {limit} transactions. "
                    "Narrow it with window_start and window_end."
                ),
            )
        return edges


def _check_window(window_start: datetime | None, window_end: datetime | None) -> None:
    """422 when a bound has no timezone or the window is empty or reversed."""
    invalid_fields = [
        {"field_name": name, "message": "Must include a timezone, for example 2020-01-01T00:00:00Z"}
        for name, value in (("window_start", window_start), ("window_end", window_end))
        if value is not None and value.tzinfo is None
    ]
    if not invalid_fields:
        try:
            filter_transactions_by_time_window([], window_start, window_end)
        except InvalidTimeWindowError:
            invalid_fields = [{"field_name": "window_end", "message": "Must be after window_start"}]
    if invalid_fields:
        raise ApplicationError(
            422, ErrorCode.VALIDATION_FAILED, "Invalid time window", invalid_fields=invalid_fields
        )
