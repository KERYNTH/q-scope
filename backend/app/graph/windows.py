"""Half-open time windows [window_start, window_end)."""

from collections.abc import Iterable
from datetime import datetime

from app.graph.models import InvalidTimeWindowError, TemporalEdge, edge_order_key


def filter_transactions_by_time_window(
    edges: Iterable[TemporalEdge],
    window_start: datetime | None = None,
    window_end: datetime | None = None,
) -> list[TemporalEdge]:
    """Edges e with window_start <= t(e) < window_end, in deterministic time order.

    A missing bound means unbounded on that side. Consecutive windows therefore partition the
    timeline: [a, b) and [b, c) share no edge and together equal [a, c).
    """
    if window_start is not None and window_end is not None and window_end <= window_start:
        raise InvalidTimeWindowError("window_end must be after window_start")
    selected = [
        edge
        for edge in edges
        if (window_start is None or edge.occurred_at >= window_start)
        and (window_end is None or edge.occurred_at < window_end)
    ]
    selected.sort(key=edge_order_key)
    return selected
