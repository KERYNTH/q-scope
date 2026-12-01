"""Degrees and whole-graph statistics of a transaction multigraph."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

import networkx

from app.graph.models import TemporalEdge


@dataclass(frozen=True, slots=True)
class AccountDegree:
    external_account_id: str
    in_degree: int
    out_degree: int


@dataclass(frozen=True, slots=True)
class GraphSummary:
    node_count: int
    edge_count: int
    parallel_edge_pair_count: int  # (source, destination) pairs that carry more than one edge
    earliest_transaction_at: datetime | None
    latest_transaction_at: datetime | None
    weakly_connected_component_count: int
    strongly_connected_component_count: int
    maximum_in_degree: int
    maximum_out_degree: int


def compute_account_degrees(edges: Iterable[TemporalEdge]) -> list[AccountDegree]:
    """in(v) and out(v) for every account that appears in an edge, sorted by account id.

    Parallel edges each count: sum of in-degrees = sum of out-degrees = number of edges.
    """
    in_degree: Counter[str] = Counter()
    out_degree: Counter[str] = Counter()
    for edge in edges:
        out_degree[edge.source_account] += 1
        in_degree[edge.destination_account] += 1
    accounts = sorted(set(in_degree) | set(out_degree))
    return [AccountDegree(account, in_degree[account], out_degree[account]) for account in accounts]


def compute_graph_summary(edges: Iterable[TemporalEdge]) -> GraphSummary:
    edge_list = list(edges)
    degrees = compute_account_degrees(edge_list)
    pair_counts = Counter((edge.source_account, edge.destination_account) for edge in edge_list)

    # Components only depend on which accounts are linked, so a simple digraph is enough.
    directed: networkx.DiGraph[str] = networkx.DiGraph()
    directed.add_nodes_from(degree.external_account_id for degree in degrees)
    directed.add_edges_from(pair_counts)

    times = [edge.occurred_at for edge in edge_list]
    return GraphSummary(
        node_count=len(degrees),
        edge_count=len(edge_list),
        parallel_edge_pair_count=sum(1 for count in pair_counts.values() if count > 1),
        earliest_transaction_at=min(times, default=None),
        latest_transaction_at=max(times, default=None),
        weakly_connected_component_count=networkx.number_weakly_connected_components(directed),
        strongly_connected_component_count=networkx.number_strongly_connected_components(directed),
        maximum_in_degree=max((degree.in_degree for degree in degrees), default=0),
        maximum_out_degree=max((degree.out_degree for degree in degrees), default=0),
    )
