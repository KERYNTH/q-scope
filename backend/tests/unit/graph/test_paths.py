"""Path search agrees with exhaustive enumeration and respects its limits."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.graph.models import Ordering, PathKind, TemporalEdge
from app.graph.paths import PathSearchResult, find_time_respecting_paths
from tests.unit.graph.brute_force import all_paths
from tests.unit.graph.builders import ACCOUNTS, edge, small_multigraphs, with_permutation

ORDERINGS = [Ordering.STRICT, Ordering.NON_STRICT, None]


def search(
    edges: list[TemporalEdge],
    start: str = "A",
    end: str = "C",
    *,
    ordering: Ordering | None = Ordering.STRICT,
    kind: PathKind = PathKind.SIMPLE,
    hops: int = 4,
    limit: int = 100,
    steps: int = 1_000_000,
) -> PathSearchResult:
    return find_time_respecting_paths(
        edges,
        start,
        end,
        ordering=ordering,
        path_kind=kind,
        maximum_hops=hops,
        maximum_paths_returned=limit,
        maximum_search_steps=steps,
    )


def path_ids(result: PathSearchResult) -> list[list[str]]:
    return [[e.source_transaction_id for e in path] for path in result.paths]


def test_time_order_decides_whether_a_path_exists() -> None:
    edges = [edge("T1", "A", "B", 5), edge("T2", "B", "C", 3)]
    assert path_ids(search(edges, ordering=None)) == [["T1", "T2"]]  # static: exists
    assert path_ids(search(edges, ordering=Ordering.STRICT)) == []  # in time: does not


def test_parallel_edges_give_separate_paths() -> None:
    edges = [edge("T1", "A", "B", 1), edge("T2", "A", "B", 2), edge("T3", "B", "C", 3)]
    assert path_ids(search(edges)) == [["T1", "T3"], ["T2", "T3"]]


def test_a_walk_may_loop_through_a_cycle_but_a_simple_path_may_not() -> None:
    edges = [
        edge("T1", "A", "B", 1),
        edge("T2", "B", "A", 2),
        edge("T3", "A", "B", 3),
        edge("T4", "B", "C", 4),
    ]
    assert path_ids(search(edges, kind=PathKind.SIMPLE)) == [["T1", "T4"], ["T3", "T4"]]
    assert path_ids(search(edges, kind=PathKind.WALK)) == [
        ["T1", "T2", "T3", "T4"],
        ["T1", "T4"],
        ["T3", "T4"],
    ]


def test_ties_are_allowed_only_when_non_strict() -> None:
    edges = [edge("T1", "A", "B", 1), edge("T2", "B", "C", 1)]
    assert path_ids(search(edges, ordering=Ordering.STRICT)) == []
    assert path_ids(search(edges, ordering=Ordering.NON_STRICT)) == [["T1", "T2"]]


def test_hop_limit_is_respected() -> None:
    edges = [edge("T1", "A", "B", 1), edge("T2", "B", "D", 2), edge("T3", "D", "C", 3)]
    assert path_ids(search(edges, hops=2)) == []
    assert path_ids(search(edges, hops=3)) == [["T1", "T2", "T3"]]


def test_the_path_limit_truncates_and_says_so() -> None:
    edges = [edge(f"T{i}", "A", "C", i) for i in range(5)]
    result = search(edges, limit=3)
    assert len(result.paths) == 3 and result.is_truncated
    exact = search(edges, limit=5)
    assert len(exact.paths) == 5 and not exact.is_truncated


def test_the_search_budget_truncates_and_says_so() -> None:
    edges = [edge(f"T{i}", "A", "B", i) for i in range(20)] + [edge("Z", "B", "C", 30)]
    assert search(edges, steps=5).is_truncated


def test_the_same_account_for_both_ends_is_rejected() -> None:
    with pytest.raises(ValueError, match="differ"):
        search([], start="A", end="A")


@given(
    edges=small_multigraphs(),
    start=st.sampled_from(ACCOUNTS),
    end=st.sampled_from(ACCOUNTS),
    ordering=st.sampled_from(ORDERINGS),
    kind=st.sampled_from(list(PathKind)),
    hops=st.integers(1, 4),
)
def test_paths_equal_exhaustive_enumeration(
    edges: list[TemporalEdge],
    start: str,
    end: str,
    ordering: Ordering | None,
    kind: PathKind,
    hops: int,
) -> None:
    if start == end:
        return
    expected = all_paths(edges, start, end, ordering, kind, hops)
    result = search(edges, start, end, ordering=ordering, kind=kind, hops=hops)
    assert list(result.paths) == expected  # same paths, same documented order
    assert not result.is_truncated


@given(
    edges=small_multigraphs(),
    ordering=st.sampled_from(ORDERINGS),
    kind=st.sampled_from(list(PathKind)),
    limit=st.integers(1, 3),
)
def test_a_limited_search_returns_the_first_paths_and_flags_the_rest(
    edges: list[TemporalEdge], ordering: Ordering | None, kind: PathKind, limit: int
) -> None:
    expected = all_paths(edges, "A", "C", ordering, kind, 4)
    result = search(edges, "A", "C", ordering=ordering, kind=kind, limit=limit)
    assert list(result.paths) == expected[:limit]
    assert result.is_truncated == (len(expected) > limit)


@given(graph=with_permutation(small_multigraphs()))
def test_input_order_does_not_change_the_result(
    graph: tuple[list[TemporalEdge], list[TemporalEdge]],
) -> None:
    edges, shuffled = graph
    assert search(shuffled, kind=PathKind.WALK) == search(edges, kind=PathKind.WALK)
