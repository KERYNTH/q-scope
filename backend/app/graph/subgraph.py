"""Bounded neighbourhood of one account."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from app.graph.models import TemporalEdge, edge_order_key


@dataclass(frozen=True, slots=True)
class Neighbourhood:
    accounts: tuple[str, ...]  # center first, then by distance, then by account id
    edges: tuple[TemporalEdge, ...]  # every edge between two selected accounts, in time order
    is_truncated: bool  # accounts within hop_count were left out because of the limit


def extract_neighbourhood(
    edges: Iterable[TemporalEdge],
    center_account: str,
    *,
    hop_count: int,
    maximum_nodes_returned: int,
) -> Neighbourhood:
    """Accounts within `hop_count` hops of the center (edge direction ignored) and the edges
    among them.

    Accounts are added nearest first, ties broken by account id, so the cut is deterministic when
    the limit is reached. The center is always included.
    """
    if hop_count < 0 or maximum_nodes_returned < 1:
        raise ValueError("hop_count must be >= 0 and maximum_nodes_returned >= 1")
    edge_list = sorted(edges, key=edge_order_key)
    neighbours: dict[str, set[str]] = defaultdict(set)
    for edge in edge_list:
        neighbours[edge.source_account].add(edge.destination_account)
        neighbours[edge.destination_account].add(edge.source_account)

    selected: list[str] = [center_account]
    seen = {center_account}
    frontier = [center_account]
    is_truncated = False
    for _ in range(hop_count):
        next_frontier: list[str] = []
        for account in frontier:
            for neighbour in sorted(neighbours.get(account, ())):
                if neighbour in seen:
                    continue
                seen.add(neighbour)
                next_frontier.append(neighbour)
        next_frontier.sort()
        room = maximum_nodes_returned - len(selected)
        if len(next_frontier) > room:
            is_truncated = True
        kept = next_frontier[: max(room, 0)]
        selected.extend(kept)
        frontier = kept
        if is_truncated or not frontier:
            break

    selected_set = set(selected)
    induced = tuple(
        edge
        for edge in edge_list
        if edge.source_account in selected_set and edge.destination_account in selected_set
    )
    return Neighbourhood(accounts=tuple(selected), edges=induced, is_truncated=is_truncated)
