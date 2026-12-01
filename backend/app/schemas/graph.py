"""Graph schemas (contract: GraphResponse/Page, GraphSummaryResponse, NodeRecord/Page,
EdgeRecord/Page, SubgraphResponse)."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.graph.activity import ActivityBucket
from app.graph.models import Ordering, TemporalEdge
from app.graph.summary import AccountDegree, GraphSummary
from app.schemas.common import PageMetadata


class GraphResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    graph_id: uuid.UUID
    dataset_id: uuid.UUID
    version_number: int
    node_count: int
    edge_count: int
    construction_config: dict[str, Any]
    created_at: datetime


class GraphPage(BaseModel):
    items: list[GraphResponse]
    page: PageMetadata


class GraphSummaryResponse(BaseModel):
    graph_id: uuid.UUID
    node_count: int
    edge_count: int
    parallel_edge_pair_count: int
    earliest_transaction_at: datetime | None
    latest_transaction_at: datetime | None
    weakly_connected_component_count: int
    strongly_connected_component_count: int
    maximum_in_degree: int
    maximum_out_degree: int

    @classmethod
    def from_summary(cls, graph_id: uuid.UUID, summary: GraphSummary) -> "GraphSummaryResponse":
        return cls(
            graph_id=graph_id,
            node_count=summary.node_count,
            edge_count=summary.edge_count,
            parallel_edge_pair_count=summary.parallel_edge_pair_count,
            earliest_transaction_at=summary.earliest_transaction_at,
            latest_transaction_at=summary.latest_transaction_at,
            weakly_connected_component_count=summary.weakly_connected_component_count,
            strongly_connected_component_count=summary.strongly_connected_component_count,
            maximum_in_degree=summary.maximum_in_degree,
            maximum_out_degree=summary.maximum_out_degree,
        )


class NodeRecord(BaseModel):
    external_account_id: str
    in_degree: int
    out_degree: int

    @classmethod
    def from_degree(cls, degree: AccountDegree) -> "NodeRecord":
        return cls(
            external_account_id=degree.external_account_id,
            in_degree=degree.in_degree,
            out_degree=degree.out_degree,
        )


class NodePage(BaseModel):
    items: list[NodeRecord]
    page: PageMetadata


class EdgeRecord(BaseModel):
    source_transaction_id: str
    source_account: str
    destination_account: str
    amount: str  # decimal string, never a float
    currency: str
    occurred_at: datetime

    @classmethod
    def from_edge(cls, edge: TemporalEdge) -> "EdgeRecord":
        return cls(
            source_transaction_id=edge.source_transaction_id,
            source_account=edge.source_account,
            destination_account=edge.destination_account,
            amount=format(edge.amount, "f"),
            currency=edge.currency,
            occurred_at=edge.occurred_at,
        )


class EdgePage(BaseModel):
    items: list[EdgeRecord]
    page: PageMetadata


class ActivityBucketRecord(BaseModel):
    bucket_start: datetime
    transaction_count: int
    total_amount_by_currency: dict[str, str]  # decimal strings, one total per currency

    @classmethod
    def from_bucket(cls, bucket: ActivityBucket) -> "ActivityBucketRecord":
        return cls(
            bucket_start=bucket.bucket_start,
            transaction_count=bucket.transaction_count,
            total_amount_by_currency={
                currency: format(total, "f")
                for currency, total in bucket.total_amount_by_currency.items()
            },
        )


class TemporalViewResponse(BaseModel):
    window_start: datetime
    window_end: datetime
    edge_count_in_window: int
    edges: list[EdgeRecord]
    activity_buckets: list[ActivityBucketRecord]
    is_truncated: bool


class PathRecord(BaseModel):
    edges: list[EdgeRecord]


class PathsResponse(BaseModel):
    paths: list[PathRecord]
    is_truncated: bool


class ReachableAccountRecord(BaseModel):
    external_account_id: str
    earliest_arrival_at: datetime | None


class ReachabilityResponse(BaseModel):
    source_account: str
    ordering: Ordering
    reachable_accounts: list[ReachableAccountRecord]
    is_truncated: bool


class SubgraphResponse(BaseModel):
    nodes: list[NodeRecord]
    edges: list[EdgeRecord]
    is_truncated: bool
