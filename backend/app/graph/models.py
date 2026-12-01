"""Plain data types shared by every graph algorithm (no database, no web framework)."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum


class Ordering(StrEnum):
    """How strictly consecutive edges of a time-respecting path must be ordered in time."""

    STRICT = "strict"  # t(e1) < t(e2) < ...
    NON_STRICT = "non_strict"  # t(e1) <= t(e2) <= ...


class PathKind(StrEnum):
    """Whether a path may visit the same account more than once."""

    SIMPLE = "simple"  # no account appears twice
    WALK = "walk"  # accounts may repeat; each transaction is still used at most once


class ActivityBucketSize(StrEnum):
    HOUR = "hour"
    DAY = "day"
    WEEK = "week"  # weeks start on Monday, UTC
    MONTH = "month"


@dataclass(frozen=True, slots=True)
class TemporalEdge:
    """One transaction: an edge of the temporal multigraph. Parallel edges are separate objects."""

    source_transaction_id: str
    source_account: str
    destination_account: str
    amount: Decimal
    currency: str
    occurred_at: datetime  # timezone-aware


def edge_order_key(edge: TemporalEdge) -> tuple[datetime, str]:
    """Deterministic total order of edges: by time, then by transaction id."""
    return (edge.occurred_at, edge.source_transaction_id)


class InvalidTimeWindowError(ValueError):
    """The window end is not after its start."""
