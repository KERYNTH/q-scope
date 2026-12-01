"""Neighbourhood extraction and activity buckets."""

from datetime import UTC, datetime
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from app.graph.activity import bucket_activity, bucket_start_for
from app.graph.models import ActivityBucketSize, TemporalEdge
from app.graph.subgraph import extract_neighbourhood
from tests.unit.graph.builders import edge, small_multigraphs

CHAIN = [
    edge("T1", "A", "B", 1),
    edge("T2", "B", "C", 2),
    edge("T3", "C", "D", 3),
    edge("T4", "E", "A", 4),
]


# ---- neighbourhood -----------------------------------------------------------------------------


def test_hops_ignore_edge_direction() -> None:
    one_hop = extract_neighbourhood(CHAIN, "A", hop_count=1, maximum_nodes_returned=10)
    assert one_hop.accounts == ("A", "B", "E")
    assert [e.source_transaction_id for e in one_hop.edges] == ["T1", "T4"]
    two_hops = extract_neighbourhood(CHAIN, "A", hop_count=2, maximum_nodes_returned=10)
    assert two_hops.accounts == ("A", "B", "E", "C")
    assert not two_hops.is_truncated


def test_zero_hops_is_just_the_center() -> None:
    result = extract_neighbourhood(CHAIN, "A", hop_count=0, maximum_nodes_returned=10)
    assert result.accounts == ("A",) and result.edges == ()


def test_the_node_limit_cuts_nearest_first_and_flags_truncation() -> None:
    result = extract_neighbourhood(CHAIN, "A", hop_count=3, maximum_nodes_returned=2)
    assert result.accounts == ("A", "B")  # ties at distance 1 broken by account id
    assert result.is_truncated
    assert [e.source_transaction_id for e in result.edges] == ["T1"]


def test_an_unknown_center_gives_only_itself() -> None:
    result = extract_neighbourhood(CHAIN, "Z", hop_count=2, maximum_nodes_returned=5)
    assert result.accounts == ("Z",) and result.edges == () and not result.is_truncated


@given(edges=small_multigraphs(), hops=st.integers(0, 3), limit=st.integers(1, 5))
def test_neighbourhood_invariants(edges: list[TemporalEdge], hops: int, limit: int) -> None:
    result = extract_neighbourhood(edges, "A", hop_count=hops, maximum_nodes_returned=limit)
    assert result.accounts[0] == "A"
    assert len(result.accounts) == len(set(result.accounts)) <= limit
    members = set(result.accounts)

    def inside(e: TemporalEdge) -> bool:
        return e.source_account in members and e.destination_account in members

    assert all(inside(e) for e in result.edges)
    # Induced: every original edge between two members is present, parallel edges included.
    assert len(result.edges) == sum(1 for e in edges if inside(e))


# ---- activity buckets --------------------------------------------------------------------------


def test_bucket_starts() -> None:
    moment = datetime(2020, 3, 18, 14, 35, 10, tzinfo=UTC)  # a Wednesday
    hour = datetime(2020, 3, 18, 14, tzinfo=UTC)
    assert bucket_start_for(moment, ActivityBucketSize.HOUR) == hour
    assert bucket_start_for(moment, ActivityBucketSize.DAY) == datetime(2020, 3, 18, tzinfo=UTC)
    assert bucket_start_for(moment, ActivityBucketSize.WEEK) == datetime(2020, 3, 16, tzinfo=UTC)
    assert bucket_start_for(moment, ActivityBucketSize.MONTH) == datetime(2020, 3, 1, tzinfo=UTC)


def test_totals_are_kept_per_currency_and_exact() -> None:
    edges = [
        edge("T1", "A", "B", 1, amount="0.10", currency="USD"),
        edge("T2", "A", "B", 2, amount="0.20", currency="USD"),
        edge("T3", "A", "B", 3, amount="5.00", currency="EUR"),
        edge("T4", "A", "B", 30, amount="1.00", currency="USD"),  # next day
    ]
    first, second = bucket_activity(edges, ActivityBucketSize.DAY)
    assert first.transaction_count == 3
    assert first.total_amount_by_currency == {"EUR": Decimal("5.00"), "USD": Decimal("0.30")}
    assert second.bucket_start == datetime(2020, 1, 2, tzinfo=UTC)


@given(edges=small_multigraphs(), size=st.sampled_from(list(ActivityBucketSize)))
def test_buckets_account_for_every_transaction_and_amount(
    edges: list[TemporalEdge], size: ActivityBucketSize
) -> None:
    buckets = bucket_activity(edges, size)
    assert sum(b.transaction_count for b in buckets) == len(edges)
    for currency in ("USD", "EUR"):
        expected = sum((e.amount for e in edges if e.currency == currency), Decimal(0))
        got = sum(
            (b.total_amount_by_currency.get(currency, Decimal(0)) for b in buckets), Decimal(0)
        )
        assert got == expected
    starts = [b.bucket_start for b in buckets]
    assert starts == sorted(set(starts))
