"""Activity over time: how many transactions, and how much money, per time bucket."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.graph.models import ActivityBucketSize, TemporalEdge


@dataclass(frozen=True, slots=True)
class ActivityBucket:
    bucket_start: datetime  # UTC
    transaction_count: int
    # Totals are kept per currency: amounts in different currencies are never added together.
    total_amount_by_currency: dict[str, Decimal]


def bucket_start_for(moment: datetime, bucket_size: ActivityBucketSize) -> datetime:
    """Start of the UTC bucket containing `moment`."""
    utc = moment.astimezone(UTC)
    hour_start = utc.replace(minute=0, second=0, microsecond=0)
    if bucket_size is ActivityBucketSize.HOUR:
        return hour_start
    day_start = hour_start.replace(hour=0)
    if bucket_size is ActivityBucketSize.DAY:
        return day_start
    if bucket_size is ActivityBucketSize.WEEK:
        return day_start - timedelta(days=day_start.weekday())  # Monday
    return day_start.replace(day=1)


def bucket_activity(
    edges: Iterable[TemporalEdge], bucket_size: ActivityBucketSize
) -> list[ActivityBucket]:
    """Non-empty buckets in time order. Empty buckets are omitted."""
    counts: dict[datetime, int] = defaultdict(int)
    totals: dict[datetime, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for edge in edges:
        start = bucket_start_for(edge.occurred_at, bucket_size)
        counts[start] += 1
        totals[start][edge.currency] += edge.amount
    return [
        ActivityBucket(start, counts[start], dict(sorted(totals[start].items())))
        for start in sorted(counts)
    ]
