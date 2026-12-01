"""Graph endpoints (read-only): records, statistics, accounts, transactions and neighbourhoods."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import CurrentUser, get_graph_query_service
from app.schemas.common import PageMetadata
from app.schemas.graph import (
    EdgePage,
    EdgeRecord,
    GraphPage,
    GraphResponse,
    GraphSummaryResponse,
    NodePage,
    NodeRecord,
    SubgraphResponse,
)
from app.services.graph_query_service import GraphQueryService

router = APIRouter(prefix="/graphs", tags=["graphs"])

GraphQueryServiceDependency = Annotated[GraphQueryService, Depends(get_graph_query_service)]
PageNumber = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=200)]
WindowStart = Annotated[datetime | None, Query(description="Inclusive lower bound.")]
WindowEnd = Annotated[datetime | None, Query(description="Exclusive upper bound.")]


@router.get("", response_model=GraphPage, operation_id="list_graphs")
def list_graphs(
    _: CurrentUser,
    graph_service: GraphQueryServiceDependency,
    dataset_id: uuid.UUID | None = None,
    page_number: PageNumber = 1,
    page_size: PageSize = 50,
) -> GraphPage:
    """Graph records, newest first, optionally for one dataset."""
    graphs, total_item_count = graph_service.list_graphs(
        dataset_id=dataset_id, page_number=page_number, page_size=page_size
    )
    return GraphPage(
        items=[GraphResponse.model_validate(graph) for graph in graphs],
        page=PageMetadata(
            page_number=page_number, page_size=page_size, total_item_count=total_item_count
        ),
    )


@router.get("/{graph_id}", response_model=GraphResponse, operation_id="get_graph")
def get_graph(
    graph_id: uuid.UUID, _: CurrentUser, graph_service: GraphQueryServiceDependency
) -> GraphResponse:
    return GraphResponse.model_validate(graph_service.get_graph(graph_id))


@router.get(
    "/{graph_id}/summary", response_model=GraphSummaryResponse, operation_id="get_graph_summary"
)
def get_graph_summary(
    graph_id: uuid.UUID, _: CurrentUser, graph_service: GraphQueryServiceDependency
) -> GraphSummaryResponse:
    """Statistics of the whole graph."""
    return GraphSummaryResponse.from_summary(graph_id, graph_service.get_summary(graph_id))


@router.get("/{graph_id}/nodes", response_model=NodePage, operation_id="list_graph_nodes")
def list_graph_nodes(
    graph_id: uuid.UUID,
    _: CurrentUser,
    graph_service: GraphQueryServiceDependency,
    window_start: WindowStart = None,
    window_end: WindowEnd = None,
    page_number: PageNumber = 1,
    page_size: PageSize = 50,
) -> NodePage:
    """Accounts active in the window with their in- and out-degree."""
    degrees, total_item_count = graph_service.list_nodes(
        graph_id,
        window_start=window_start,
        window_end=window_end,
        page_number=page_number,
        page_size=page_size,
    )
    return NodePage(
        items=[NodeRecord.from_degree(degree) for degree in degrees],
        page=PageMetadata(
            page_number=page_number, page_size=page_size, total_item_count=total_item_count
        ),
    )


@router.get("/{graph_id}/edges", response_model=EdgePage, operation_id="list_graph_edges")
def list_graph_edges(
    graph_id: uuid.UUID,
    _: CurrentUser,
    graph_service: GraphQueryServiceDependency,
    window_start: WindowStart = None,
    window_end: WindowEnd = None,
    source_account: str | None = None,
    destination_account: str | None = None,
    page_number: PageNumber = 1,
    page_size: PageSize = 50,
) -> EdgePage:
    """Transactions in time order. Parallel edges are never merged."""
    edges, total_item_count = graph_service.list_edges(
        graph_id,
        window_start=window_start,
        window_end=window_end,
        source_account=source_account,
        destination_account=destination_account,
        page_number=page_number,
        page_size=page_size,
    )
    return EdgePage(
        items=[EdgeRecord.from_edge(edge) for edge in edges],
        page=PageMetadata(
            page_number=page_number, page_size=page_size, total_item_count=total_item_count
        ),
    )


@router.get(
    "/{graph_id}/subgraph", response_model=SubgraphResponse, operation_id="get_graph_subgraph"
)
def get_graph_subgraph(
    graph_id: uuid.UUID,
    _: CurrentUser,
    graph_service: GraphQueryServiceDependency,
    center_account: str,
    hop_count: Annotated[int, Query(ge=1, le=3)] = 1,
    maximum_nodes_returned: Annotated[int, Query(ge=1, le=2000)] = 500,
    window_start: WindowStart = None,
    window_end: WindowEnd = None,
) -> SubgraphResponse:
    """The neighbourhood of an account, nearest accounts first."""
    view = graph_service.get_subgraph(
        graph_id,
        center_account=center_account,
        hop_count=hop_count,
        maximum_nodes_returned=maximum_nodes_returned,
        window_start=window_start,
        window_end=window_end,
    )
    return SubgraphResponse(
        nodes=[NodeRecord.from_degree(degree) for degree in view.degrees],
        edges=[EdgeRecord.from_edge(edge) for edge in view.edges],
        is_truncated=view.is_truncated,
    )
