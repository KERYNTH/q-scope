"""Small helpers for building temporal multigraphs in tests."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from hypothesis import strategies as st

from app.graph.models import TemporalEdge

ORIGIN = datetime(2020, 1, 1, tzinfo=UTC)
ACCOUNTS = ["A", "B", "C", "D"]


def at(hours: int) -> datetime:
    """A moment `hours` after the origin; small integers make ties easy to build."""
    return ORIGIN + timedelta(hours=hours)


def edge(
    transaction_id: str,
    source: str,
    destination: str,
    hours: int,
    *,
    amount: str = "1.00",
    currency: str = "USD",
) -> TemporalEdge:
    return TemporalEdge(transaction_id, source, destination, Decimal(amount), currency, at(hours))


def with_permutation(
    graphs: st.SearchStrategy[list[TemporalEdge]],
) -> st.SearchStrategy[tuple[list[TemporalEdge], list[TemporalEdge]]]:
    """A graph together with the same edges listed in another order."""
    return graphs.flatmap(lambda edges: st.tuples(st.just(edges), st.permutations(edges)))


@st.composite
def small_multigraphs(draw: st.DrawFn, *, maximum_edges: int = 6) -> list[TemporalEdge]:
    """Few accounts and few distinct times, so parallel edges and timestamp ties are common."""
    count = draw(st.integers(min_value=0, max_value=maximum_edges))
    edges: list[TemporalEdge] = []
    for index in range(count):
        source = draw(st.sampled_from(ACCOUNTS))
        destination = draw(st.sampled_from([a for a in ACCOUNTS if a != source]))
        hours = draw(st.integers(min_value=0, max_value=3))
        amount = draw(st.decimals(min_value=0, max_value=100, places=2))
        currency = draw(st.sampled_from(["USD", "EUR"]))
        edges.append(TemporalEdge(f"T{index}", source, destination, amount, currency, at(hours)))
    return edges
