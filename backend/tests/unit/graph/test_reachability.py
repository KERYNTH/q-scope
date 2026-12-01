"""Temporal reachability agrees with the definition, and differs from static reachability."""

from hypothesis import given
from hypothesis import strategies as st

from app.graph.models import Ordering, TemporalEdge
from app.graph.reachability import compute_temporal_reachability
from tests.unit.graph.brute_force import earliest_arrivals
from tests.unit.graph.builders import ACCOUNTS, at, edge, small_multigraphs, with_permutation


def test_a_static_path_can_exist_without_a_time_respecting_one() -> None:
    edges = [edge("T1", "A", "B", 5), edge("T2", "B", "C", 3)]  # A->B at 5, B->C at 3
    reached = compute_temporal_reachability(edges, "A", Ordering.STRICT)
    assert set(reached) == {"A", "B"}  # C is statically reachable but not in time


def test_the_source_has_no_arrival_time_and_others_have_the_earliest() -> None:
    edges = [edge("T1", "A", "B", 4), edge("T2", "A", "B", 2), edge("T3", "B", "C", 6)]
    assert compute_temporal_reachability(edges, "A", Ordering.STRICT) == {
        "A": None,
        "B": at(2),
        "C": at(6),
    }


def test_ties_chain_only_in_non_strict_mode() -> None:
    edges = [edge("T1", "A", "B", 1), edge("T2", "B", "C", 1)]
    assert set(compute_temporal_reachability(edges, "A", Ordering.STRICT)) == {"A", "B"}
    assert set(compute_temporal_reachability(edges, "A", Ordering.NON_STRICT)) == {"A", "B", "C"}


def test_non_strict_ties_chain_regardless_of_listing_order() -> None:
    edges = [edge("T1", "C", "D", 1), edge("T2", "B", "C", 1), edge("T3", "A", "B", 1)]
    assert set(compute_temporal_reachability(edges, "A", Ordering.NON_STRICT)) == set("ABCD")


def test_reachability_is_not_symmetric() -> None:
    edges = [edge("T1", "A", "B", 1)]
    assert "B" in compute_temporal_reachability(edges, "A", Ordering.STRICT)
    assert set(compute_temporal_reachability(edges, "B", Ordering.STRICT)) == {"B"}


def test_an_unknown_source_reaches_only_itself() -> None:
    reached = compute_temporal_reachability([edge("T1", "A", "B", 1)], "Z", Ordering.STRICT)
    assert reached == {"Z": None}


@given(
    edges=small_multigraphs(),
    source=st.sampled_from(ACCOUNTS),
    ordering=st.sampled_from(list(Ordering)),
)
def test_reachability_equals_exhaustive_path_enumeration(
    edges: list[TemporalEdge], source: str, ordering: Ordering
) -> None:
    assert compute_temporal_reachability(edges, source, ordering) == earliest_arrivals(
        edges, source, ordering
    )


@given(graph=with_permutation(small_multigraphs()), ordering=st.sampled_from(list(Ordering)))
def test_input_order_does_not_change_the_result(
    graph: tuple[list[TemporalEdge], list[TemporalEdge]], ordering: Ordering
) -> None:
    edges, shuffled = graph
    assert compute_temporal_reachability(shuffled, "A", ordering) == compute_temporal_reachability(
        edges, "A", ordering
    )
