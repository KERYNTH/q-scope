"""Half-open windows partition the timeline."""

from datetime import timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.graph.models import InvalidTimeWindowError, TemporalEdge
from app.graph.windows import filter_transactions_by_time_window
from tests.unit.graph.builders import at, edge, small_multigraphs, with_permutation

EDGES = [edge("T1", "A", "B", 1), edge("T2", "B", "C", 2), edge("T3", "C", "A", 3)]


def ids(edges: list[TemporalEdge]) -> list[str]:
    return [e.source_transaction_id for e in edges]


def test_window_includes_start_and_excludes_end() -> None:
    assert ids(filter_transactions_by_time_window(EDGES, at(1), at(3))) == ["T1", "T2"]


def test_missing_bounds_mean_unbounded() -> None:
    assert ids(filter_transactions_by_time_window(EDGES)) == ["T1", "T2", "T3"]
    assert ids(filter_transactions_by_time_window(EDGES, window_start=at(2))) == ["T2", "T3"]
    assert ids(filter_transactions_by_time_window(EDGES, window_end=at(2))) == ["T1"]


@pytest.mark.parametrize("hours", [0, -1])
def test_an_empty_or_reversed_window_is_rejected(hours: int) -> None:
    with pytest.raises(InvalidTimeWindowError):
        filter_transactions_by_time_window(EDGES, at(2), at(2) + timedelta(hours=hours))


def test_output_is_ordered_by_time_then_transaction_id() -> None:
    tied = [edge("T9", "A", "B", 1), edge("T2", "A", "B", 1), edge("T5", "A", "B", 0)]
    assert ids(filter_transactions_by_time_window(tied)) == ["T5", "T2", "T9"]


@given(
    edges=small_multigraphs(),
    boundaries=st.lists(st.integers(0, 4), min_size=3, max_size=3, unique=True).map(sorted),
)
def test_consecutive_windows_partition_their_union(
    edges: list[TemporalEdge], boundaries: list[int]
) -> None:
    a, b, c = (at(hours) for hours in boundaries)
    first = ids(filter_transactions_by_time_window(edges, a, b))
    second = ids(filter_transactions_by_time_window(edges, b, c))
    combined = ids(filter_transactions_by_time_window(edges, a, c))
    assert not set(first) & set(second)  # [a,b) ∩ [b,c) = ∅
    assert sorted(first + second) == sorted(combined)  # [a,b) ∪ [b,c) = [a,c)


@given(graph=with_permutation(small_multigraphs()))
def test_input_order_does_not_change_the_result(
    graph: tuple[list[TemporalEdge], list[TemporalEdge]],
) -> None:
    edges, shuffled = graph
    assert filter_transactions_by_time_window(shuffled, at(1), at(3)) == (
        filter_transactions_by_time_window(edges, at(1), at(3))
    )
