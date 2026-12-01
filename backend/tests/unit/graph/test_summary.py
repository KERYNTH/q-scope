"""Degrees, components and statistics of a transaction multigraph."""

from hypothesis import given

from app.graph.models import TemporalEdge
from app.graph.summary import compute_account_degrees, compute_graph_summary
from tests.unit.graph.builders import ACCOUNTS, at, edge, small_multigraphs


def test_an_empty_graph_has_a_zero_summary() -> None:
    summary = compute_graph_summary([])
    assert summary.node_count == summary.edge_count == 0
    assert summary.earliest_transaction_at is None and summary.latest_transaction_at is None
    assert summary.weakly_connected_component_count == 0
    assert summary.strongly_connected_component_count == 0


def test_parallel_edges_are_counted_separately() -> None:
    edges = [edge("T1", "A", "B", 1), edge("T2", "A", "B", 2), edge("T3", "B", "C", 3)]
    summary = compute_graph_summary(edges)
    assert (summary.node_count, summary.edge_count) == (3, 3)
    assert summary.parallel_edge_pair_count == 1  # only (A, B)
    assert summary.maximum_out_degree == 2 and summary.maximum_in_degree == 2
    assert summary.earliest_transaction_at == at(1) and summary.latest_transaction_at == at(3)


def test_components_of_a_chain_a_cycle_and_a_separate_pair() -> None:
    edges = [
        edge("T1", "A", "B", 1),  # chain A -> B -> C: one weak, three strong components
        edge("T2", "B", "C", 2),
        edge("T3", "D", "E", 1),  # cycle D -> E -> D: one weak, one strong component
        edge("T4", "E", "D", 2),
    ]
    summary = compute_graph_summary(edges)
    assert summary.weakly_connected_component_count == 2
    assert summary.strongly_connected_component_count == 4  # {A}, {B}, {C}, {D, E}


def reach_closure(edges: list[TemporalEdge]) -> dict[str, set[str]]:
    reach = {a: {a} for a in ACCOUNTS}
    changed = True
    while changed:
        changed = False
        for e in edges:
            for account in ACCOUNTS:
                reached = reach[account]
                if e.source_account in reached and e.destination_account not in reached:
                    reached.add(e.destination_account)
                    changed = True
    return reach


@given(edges=small_multigraphs())
def test_summary_matches_definitions(edges: list[TemporalEdge]) -> None:
    degrees = compute_account_degrees(edges)
    summary = compute_graph_summary(edges)
    present = {e.source_account for e in edges} | {e.destination_account for e in edges}

    # Handshake identity: every edge adds one out-degree and one in-degree.
    assert sum(d.in_degree for d in degrees) == sum(d.out_degree for d in degrees) == len(edges)
    assert {d.external_account_id for d in degrees} == present
    assert summary.node_count == len(present) and summary.edge_count == len(edges)

    reach = reach_closure(edges)
    strong = {frozenset(a for a in present if a in reach[b] and b in reach[a]) for b in present}
    assert summary.strongly_connected_component_count == len(strong)
    assert summary.weakly_connected_component_count == len(_weak_components(edges, present))


def _weak_components(edges: list[TemporalEdge], present: set[str]) -> list[set[str]]:
    components = [{account} for account in sorted(present)]
    for e in edges:
        first = next(c for c in components if e.source_account in c)
        second = next(c for c in components if e.destination_account in c)
        if first is not second:
            first |= second
            components.remove(second)
    return components
