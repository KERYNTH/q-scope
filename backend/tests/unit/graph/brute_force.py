"""Slow, obviously-correct definitions used to check the real algorithms.

They follow research/temporal_graph_model.md literally: enumerate every sequence of distinct
edges and test the definition. Only usable on graphs of a handful of edges.
"""

from datetime import datetime
from itertools import pairwise, permutations

from app.graph.models import Ordering, PathKind, TemporalEdge, edge_order_key


def is_valid_path(
    sequence: tuple[TemporalEdge, ...],
    from_account: str,
    to_account: str,
    ordering: Ordering | None,
    path_kind: PathKind,
) -> bool:
    if not sequence or sequence[0].source_account != from_account:
        return False
    if sequence[-1].destination_account != to_account:
        return False
    for first, second in pairwise(sequence):
        if first.destination_account != second.source_account:
            return False
        if ordering is Ordering.STRICT and not first.occurred_at < second.occurred_at:
            return False
        if ordering is Ordering.NON_STRICT and not first.occurred_at <= second.occurred_at:
            return False
    if path_kind is PathKind.SIMPLE:
        accounts = [from_account] + [e.destination_account for e in sequence]
        if len(set(accounts)) != len(accounts):
            return False
    return True


def all_paths(
    edges: list[TemporalEdge],
    from_account: str,
    to_account: str,
    ordering: Ordering | None,
    path_kind: PathKind,
    maximum_hops: int,
) -> list[tuple[TemporalEdge, ...]]:
    """Every valid path, in the order the search is documented to return them."""
    found = [
        sequence
        for length in range(1, min(maximum_hops, len(edges)) + 1)
        for sequence in permutations(edges, length)
        if is_valid_path(sequence, from_account, to_account, ordering, path_kind)
    ]
    found.sort(key=lambda sequence: [edge_order_key(e) for e in sequence])
    return found


def earliest_arrivals(
    edges: list[TemporalEdge], source_account: str, ordering: Ordering
) -> dict[str, datetime | None]:
    arrivals: dict[str, datetime | None] = {source_account: None}
    accounts = {e.source_account for e in edges} | {e.destination_account for e in edges}
    for target in sorted(accounts - {source_account}):
        times = [
            sequence[-1].occurred_at
            for length in range(1, len(edges) + 1)
            for sequence in permutations(edges, length)
            if is_valid_path(sequence, source_account, target, ordering, PathKind.WALK)
        ]
        if times:
            arrivals[target] = min(times)
    return arrivals
