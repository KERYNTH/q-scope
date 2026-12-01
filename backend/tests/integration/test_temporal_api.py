"""Temporal endpoints: view, paths and reachability.

Two kinds of check: hand-built cases whose answers follow from reasoning
(transactions_temporal_cases.csv), and equivalence with the pure engine on the larger CSV, so
that the SQL and the Python implementations agree.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.graph.activity import bucket_activity
from app.graph.models import ActivityBucketSize, Ordering, PathKind
from app.graph.paths import find_time_respecting_paths
from app.graph.reachability import compute_temporal_reachability
from app.graph.windows import filter_transactions_by_time_window
from app.services import graph_query_service
from tests.graph_api_helpers import EDGES, ImportedGraph, iso, oracle_instant
from tests.pipeline_helpers import Pipeline, fixture_bytes

ClientFactory = Callable[..., TestClient]


@pytest.fixture
def pipeline(database_session: Session, make_client: ClientFactory, storage_root: Path) -> Pipeline:
    return Pipeline(database_session, make_client(), storage_root)


def import_fixture(pipeline: Pipeline, name: str) -> ImportedGraph:
    dataset_id, job = pipeline.upload_and_run(fixture_bytes(name))
    assert job["status"] == "succeeded", job
    return ImportedGraph(pipeline, job["resulting_graph_id"], dataset_id)


@pytest.fixture
def imported(pipeline: Pipeline) -> ImportedGraph:
    return import_fixture(pipeline, "transactions_small_valid.csv")


@pytest.fixture
def cases(pipeline: Pipeline) -> ImportedGraph:
    return import_fixture(pipeline, "transactions_temporal_cases.csv")


def path_ids(body: dict[str, Any]) -> list[list[str]]:
    return [[e["source_transaction_id"] for e in path["edges"]] for path in body["paths"]]


# ---- temporal view -----------------------------------------------------------------------------


@pytest.mark.parametrize("size", list(ActivityBucketSize))
def test_activity_buckets_equal_the_engine_for_every_bucket_size(
    imported: ImportedGraph, size: ActivityBucketSize
) -> None:
    """Checks the SQL bucketing (UTC, Monday weeks, per-currency exact sums) against Python."""
    body = imported.ok(
        "/temporal",
        window_start="2019-12-01T00:00:00Z",
        window_end="2020-06-01T00:00:00Z",
        bucket=size.value,
    )
    expected = bucket_activity(EDGES, size)
    got = [
        (
            oracle_instant(b["bucket_start"]),
            b["transaction_count"],
            {currency: Decimal(total) for currency, total in b["total_amount_by_currency"].items()},
        )
        for b in body["activity_buckets"]
    ]
    want = [(b.bucket_start, b.transaction_count, b.total_amount_by_currency) for b in expected]
    assert got == want
    assert sum(count for _, count, _ in got) == body["edge_count_in_window"] == 40


def test_money_totals_are_exact_and_never_mixed_across_currencies(cases: ImportedGraph) -> None:
    body = cases.ok(
        "/temporal",
        window_start="2020-01-01T00:00:00Z",
        window_end="2020-02-01T00:00:00Z",
        bucket="month",
    )
    (january,) = body["activity_buckets"]
    assert january["bucket_start"] == "2020-01-01T00:00:00Z"
    assert january["transaction_count"] == 4
    assert january["total_amount_by_currency"] == {"EUR": "15.0000", "USD": "150.0000"}


def test_the_window_is_half_open_and_reported_back(cases: ImportedGraph) -> None:
    body = cases.ok(
        "/temporal", window_start="2020-01-03T00:00:00Z", window_end="2020-01-06T00:00:00Z"
    )
    assert body["window_start"] == "2020-01-03T00:00:00Z"
    assert body["window_end"] == "2020-01-06T00:00:00Z"
    ids = [e["source_transaction_id"] for e in body["edges"]]
    assert ids == ["C02", "C01"]  # C03 and C04 happen exactly at the end, so they are outside
    assert body["edge_count_in_window"] == 2 and body["is_truncated"] is False


def test_edges_are_cut_at_the_limit_while_counts_and_buckets_stay_complete(
    imported: ImportedGraph,
) -> None:
    body = imported.ok(
        "/temporal",
        window_start="2019-12-01T00:00:00Z",
        window_end="2020-06-01T00:00:00Z",
        maximum_edges_returned=5,
    )
    assert body["is_truncated"] is True
    assert [e["source_transaction_id"] for e in body["edges"]] == [
        e.source_transaction_id for e in EDGES[:5]
    ]
    assert body["edge_count_in_window"] == 40
    assert sum(b["transaction_count"] for b in body["activity_buckets"]) == 40


def test_an_empty_window_gives_an_empty_view(cases: ImportedGraph) -> None:
    body = cases.ok(
        "/temporal", window_start="2021-01-01T00:00:00Z", window_end="2021-02-01T00:00:00Z"
    )
    assert body["edges"] == [] and body["activity_buckets"] == []
    assert body["edge_count_in_window"] == 0 and body["is_truncated"] is False


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"window_start": "2020-01-01T00:00:00Z"},
        {"window_end": "2020-02-01T00:00:00Z"},
        {"window_start": "2020-02-01T00:00:00Z", "window_end": "2020-01-01T00:00:00Z"},
        {"window_start": "2020-01-01T00:00:00", "window_end": "2020-02-01T00:00:00Z"},
        {
            "window_start": "2020-01-01T00:00:00Z",
            "window_end": "2020-02-01T00:00:00Z",
            "bucket": "year",
        },
        {
            "window_start": "2020-01-01T00:00:00Z",
            "window_end": "2020-02-01T00:00:00Z",
            "maximum_edges_returned": 5001,
        },
    ],
)
def test_the_temporal_view_rejects_bad_requests(
    cases: ImportedGraph, params: dict[str, Any]
) -> None:
    assert cases.get("/temporal", **params).status_code == 422


def test_too_many_buckets_are_refused_with_advice(
    cases: ImportedGraph, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(graph_query_service, "MAXIMUM_ACTIVITY_BUCKETS", 3)
    response = cases.get(
        "/temporal",
        window_start="2020-01-01T00:00:00Z",
        window_end="2020-03-01T00:00:00Z",
        bucket="hour",
    )
    assert response.status_code == 422
    body = response.json()
    assert body["error_code"] == "QUERY_LIMIT_EXCEEDED"
    assert "larger bucket" in body["detail"]


# ---- reachability ------------------------------------------------------------------------------


def test_time_order_decides_what_is_reachable(cases: ImportedGraph) -> None:
    strict = cases.ok("/reachability", source_account="A")
    assert strict["source_account"] == "A" and strict["ordering"] == "strict"
    assert strict["reachable_accounts"] == [
        {"external_account_id": "A", "earliest_arrival_at": None},
        {"external_account_id": "B", "earliest_arrival_at": "2020-01-05T00:00:00Z"},
        {"external_account_id": "D", "earliest_arrival_at": "2020-01-06T00:00:00Z"},
    ]  # C needs B->C on Jan 3, before A reaches B on Jan 5; E needs a tie
    assert strict["is_truncated"] is False


def test_ties_chain_only_when_non_strict(cases: ImportedGraph) -> None:
    body = cases.ok("/reachability", source_account="A", ordering="non_strict")
    assert [a["external_account_id"] for a in body["reachable_accounts"]] == ["A", "B", "D", "E"]


def test_reachability_is_not_symmetric(cases: ImportedGraph) -> None:
    from_b = cases.ok("/reachability", source_account="B")
    assert [a["external_account_id"] for a in from_b["reachable_accounts"]] == ["B", "C", "D"]
    to_a = [
        a["external_account_id"]
        for a in cases.ok("/reachability", source_account="C")["reachable_accounts"]
    ]
    assert to_a == ["C"]


def test_a_window_restricts_reachability(cases: ImportedGraph) -> None:
    body = cases.ok("/reachability", source_account="A", window_end="2020-01-06T00:00:00Z")
    assert [a["external_account_id"] for a in body["reachable_accounts"]] == ["A", "B"]


def test_reachability_is_cut_at_the_limit_and_says_so(cases: ImportedGraph) -> None:
    body = cases.ok(
        "/reachability", source_account="A", ordering="non_strict", maximum_accounts_returned=2
    )
    assert [a["external_account_id"] for a in body["reachable_accounts"]] == ["A", "B"]
    assert body["is_truncated"] is True


@pytest.mark.parametrize("source", ["A", "C", "H", "E"])
@pytest.mark.parametrize("ordering", list(Ordering))
def test_reachability_equals_the_engine_on_the_larger_csv(
    imported: ImportedGraph, source: str, ordering: Ordering
) -> None:
    arrivals = compute_temporal_reachability(EDGES, source, ordering)
    expected = [
        (source, None),
        *sorted((account, t) for account, t in arrivals.items() if t is not None),
    ]
    expected = [expected[0], *sorted(expected[1:], key=lambda item: (item[1], item[0]))]
    body = imported.ok("/reachability", source_account=source, ordering=ordering.value)
    got = [
        (
            a["external_account_id"],
            oracle_instant(a["earliest_arrival_at"]) if a["earliest_arrival_at"] else None,
        )
        for a in body["reachable_accounts"]
    ]
    assert got == expected


def test_an_unknown_source_is_not_found(cases: ImportedGraph) -> None:
    response = cases.get("/reachability", source_account="NOBODY")
    assert response.status_code == 404 and response.json()["error_code"] == "RESOURCE_NOT_FOUND"


def test_reachability_requires_a_source_and_a_valid_ordering(cases: ImportedGraph) -> None:
    assert cases.get("/reachability").status_code == 422
    assert cases.get("/reachability", source_account="A", ordering="sometimes").status_code == 422


# ---- paths -------------------------------------------------------------------------------------


def test_a_static_path_can_exist_without_a_time_respecting_one(cases: ImportedGraph) -> None:
    static = cases.ok("/paths", from_account="A", to_account="C", temporal_mode="static")
    assert path_ids(static) == [["C01", "C02"]]
    in_time = cases.ok("/paths", from_account="A", to_account="C")
    assert in_time["paths"] == [] and in_time["is_truncated"] is False


def test_strict_and_non_strict_differ_exactly_on_ties(cases: ImportedGraph) -> None:
    assert cases.ok("/paths", from_account="A", to_account="E")["paths"] == []
    body = cases.ok("/paths", from_account="A", to_account="E", ordering="non_strict")
    assert path_ids(body) == [["C01", "C03", "C04"]]


def test_the_ordering_parameter_is_ignored_for_static_paths(cases: ImportedGraph) -> None:
    body = cases.ok(
        "/paths", from_account="A", to_account="C", temporal_mode="static", ordering="strict"
    )
    assert path_ids(body) == [["C01", "C02"]]


def test_a_walk_may_loop_where_a_simple_path_may_not(cases: ImportedGraph) -> None:
    simple = cases.ok("/paths", from_account="F", to_account="H")
    assert path_ids(simple) == [["C05", "C08"], ["C07", "C08"]]
    walk = cases.ok("/paths", from_account="F", to_account="H", path_kind="walk")
    assert path_ids(walk) == [["C05", "C06", "C07", "C08"], ["C05", "C08"], ["C07", "C08"]]


def test_each_path_is_a_list_of_complete_edges(cases: ImportedGraph) -> None:
    body = cases.ok("/paths", from_account="A", to_account="D")
    (path,) = body["paths"]
    assert path["edges"] == [
        {
            "source_transaction_id": "C01",
            "source_account": "A",
            "destination_account": "B",
            "amount": "100.0000",
            "currency": "USD",
            "occurred_at": "2020-01-05T00:00:00Z",
        },
        {
            "source_transaction_id": "C03",
            "source_account": "B",
            "destination_account": "D",
            "amount": "10.0000",
            "currency": "EUR",
            "occurred_at": "2020-01-06T00:00:00Z",
        },
    ]


def test_the_hop_limit_and_the_path_limit_are_respected(cases: ImportedGraph) -> None:
    assert cases.ok("/paths", from_account="A", to_account="D", maximum_hops=1)["paths"] == []
    limited = cases.ok(
        "/paths", from_account="F", to_account="H", path_kind="walk", maximum_paths_returned=2
    )
    assert len(limited["paths"]) == 2 and limited["is_truncated"] is True


def test_a_window_restricts_paths(cases: ImportedGraph) -> None:
    body = cases.ok("/paths", from_account="F", to_account="H", window_start="2020-02-02T00:00:00Z")
    assert path_ids(body) == [["C07", "C08"]]


@pytest.mark.parametrize(
    ("start", "end", "mode", "ordering", "kind"),
    [
        (a, b, mode, ordering, kind)
        for a, b in [("A", "H"), ("B", "G"), ("D", "F"), ("E", "A")]
        for mode, ordering in [
            ("time_respecting", "strict"),
            ("time_respecting", "non_strict"),
            ("static", "strict"),
        ]
        for kind in ("simple", "walk")
    ],
)
def test_paths_equal_the_engine_on_the_larger_csv(
    imported: ImportedGraph, start: str, end: str, mode: str, ordering: str, kind: str
) -> None:
    expected = find_time_respecting_paths(
        EDGES,
        start,
        end,
        ordering=Ordering(ordering) if mode == "time_respecting" else None,
        path_kind=PathKind(kind),
        maximum_hops=3,
        maximum_paths_returned=20,
    )
    body = imported.ok(
        "/paths",
        from_account=start,
        to_account=end,
        temporal_mode=mode,
        ordering=ordering,
        path_kind=kind,
        maximum_hops=3,
    )
    assert path_ids(body) == [[e.source_transaction_id for e in path] for path in expected.paths]
    assert body["is_truncated"] == expected.is_truncated


def test_the_same_account_for_both_ends_is_a_validation_error(cases: ImportedGraph) -> None:
    response = cases.get("/paths", from_account="A", to_account="A")
    assert response.status_code == 422
    assert response.json()["invalid_fields"][0]["field_name"] == "to_account"


@pytest.mark.parametrize(("start", "end"), [("NOBODY", "A"), ("A", "NOBODY")])
def test_an_unknown_account_is_not_found(cases: ImportedGraph, start: str, end: str) -> None:
    response = cases.get("/paths", from_account=start, to_account=end)
    assert response.status_code == 404 and response.json()["error_code"] == "RESOURCE_NOT_FOUND"


@pytest.mark.parametrize(
    "params",
    [
        {"maximum_hops": 0},
        {"maximum_hops": 7},
        {"maximum_paths_returned": 0},
        {"maximum_paths_returned": 101},
        {"temporal_mode": "sometimes"},
        {"path_kind": "trail"},
        {"window_start": "2020-02-01T00:00:00Z", "window_end": "2020-01-01T00:00:00Z"},
    ],
)
def test_path_parameters_are_validated(cases: ImportedGraph, params: dict[str, Any]) -> None:
    assert cases.get("/paths", from_account="A", to_account="B", **params).status_code == 422


# ---- limits and access -------------------------------------------------------------------------


def test_algorithms_refuse_a_window_over_the_in_memory_limit(
    pipeline: Pipeline, make_client: ClientFactory
) -> None:
    graph = import_fixture(pipeline, "transactions_small_valid.csv")
    client = make_client(max_edges_loaded_for_analysis=10)
    base = f"/api/v1/graphs/{graph.graph_id}"
    for suffix, params in [
        ("/paths", {"from_account": "A", "to_account": "H"}),
        ("/reachability", {"source_account": "A"}),
    ]:
        refused = client.get(base + suffix, headers=pipeline.headers, params=params)
        assert refused.status_code == 422, suffix
        assert refused.json()["error_code"] == "QUERY_LIMIT_EXCEEDED"


def test_unknown_graphs_are_not_found_and_missing_tokens_are_refused(
    cases: ImportedGraph,
) -> None:
    client, headers = cases.pipeline.client, cases.pipeline.headers
    missing = "00000000-0000-4000-8000-000000000000"
    window = {"window_start": "2020-01-01T00:00:00Z", "window_end": "2020-02-01T00:00:00Z"}
    for suffix, params in [
        ("/temporal", window),
        ("/paths", {"from_account": "A", "to_account": "B"}),
        ("/reachability", {"source_account": "A"}),
    ]:
        assert (
            client.get(
                f"/api/v1/graphs/{missing}{suffix}", headers=headers, params=params
            ).status_code
            == 404
        )
        unauthenticated = client.get(f"/api/v1/graphs/{cases.graph_id}{suffix}", params=params)
        assert unauthenticated.status_code == 401, suffix


def test_edges_in_a_window_match_the_pure_filter(imported: ImportedGraph) -> None:
    """The temporal view and the pure window filter select exactly the same transactions."""
    start, end = datetime(2020, 1, 6, tzinfo=UTC), datetime(2020, 3, 1, tzinfo=UTC)
    body = imported.ok(
        "/temporal",
        window_start=iso(start),
        window_end=iso(end),
        maximum_edges_returned=5000,
    )
    expected = filter_transactions_by_time_window(EDGES, start, end)
    assert [e["source_transaction_id"] for e in body["edges"]] == [
        e.source_transaction_id for e in expected
    ]
