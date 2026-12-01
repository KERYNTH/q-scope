"""Temporal reachability: which accounts can money starting at one account reach, and when."""

from collections.abc import Iterable
from datetime import datetime
from itertools import groupby

from app.graph.models import Ordering, TemporalEdge, edge_order_key


def compute_temporal_reachability(
    edges: Iterable[TemporalEdge], source_account: str, ordering: Ordering
) -> dict[str, datetime | None]:
    """Earliest arrival time at every account reachable from `source_account`.

    The source maps to None (it is there from the start). An edge (u, v, t) extends reachability
    when u was reached strictly before t (STRICT) or no later than t (NON_STRICT).

    Edges are scanned once in time order. Under STRICT a tie cannot chain, so one pass is enough.
    Under NON_STRICT, edges sharing a timestamp may chain, so each group of equal timestamps is
    repeated until nothing new is reached. Waiting at an account is always allowed, which is why
    keeping only the earliest arrival loses nothing.
    """
    earliest_arrival: dict[str, datetime | None] = {source_account: None}
    ordered = sorted(edges, key=edge_order_key)
    for moment, group in groupby(ordered, key=lambda edge: edge.occurred_at):
        same_time_edges = list(group)
        while True:
            reached_something_new = False
            for edge in same_time_edges:
                if edge.source_account not in earliest_arrival:
                    continue
                if ordering is Ordering.STRICT:
                    arrival = earliest_arrival[edge.source_account]
                    if arrival is not None and arrival >= moment:
                        continue
                if edge.destination_account not in earliest_arrival:
                    earliest_arrival[edge.destination_account] = moment
                    reached_something_new = True
            if ordering is Ordering.STRICT or not reached_something_new:
                break
    return earliest_arrival
