"""Graph read endpoints: every answer is compared with numbers computed from the source CSV."""

import csv
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.graph.models import TemporalEdge
from app.graph.subgraph import extract_neighbourhood
from app.graph.summary import compute_graph_summary
from tests.api_helpers import bearer, token_for
from tests.factories import create_user_with_password
from tests.pipeline_helpers import FIXTURES, Pipeline, fixture_bytes

ClientFactory = Callable[..., TestClient]


def oracle_instant(text: str) -> datetime:
    """Independent expectation: stdlib ISO parsing, naive means UTC."""
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone(UTC)


def csv_edges() -> list[TemporalEdge]:
    with (FIXTURES / "transactions_small_valid.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    return sorted(
        (
            TemporalEdge(
                row["transaction_id"],
                row["source_account"],
                row["destination_account"],
                Decimal(row["amount"]),
                row["currency"],
                oracle_instant(row["timestamp"]),
            )
            for row in rows
        ),
        key=lambda edge: (edge.occurred_at, edge.source_transaction_id),
    )


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class ImportedGraph:
    pipeline: Pipeline
    graph_id: str
    dataset_id: uuid.UUID

    def get(self, suffix: str = "", **params: Any) -> httpx.Response:
        return self.pipeline.client.get(
            f"/api/v1/graphs/{self.graph_id}{suffix}", headers=self.pipeline.headers, params=params
        )

    def ok(self, suffix: str = "", **params: Any) -> dict[str, Any]:
        response = self.get(suffix, **params)
        assert response.status_code == 200, response.text
        body: dict[str, Any] = response.json()
        return body

    def all_pages(self, suffix: str, page_size: int = 7, **params: Any) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        page_number = 1
        while True:
            body = self.ok(suffix, page_number=page_number, page_size=page_size, **params)
            items.extend(body["items"])
            if len(items) >= body["page"]["total_item_count"]:
                return items
            page_number += 1


@pytest.fixture
def pipeline(database_session: Session, make_client: ClientFactory, storage_root: Path) -> Pipeline:
    return Pipeline(database_session, make_client(), storage_root)


@pytest.fixture
def imported(pipeline: Pipeline) -> ImportedGraph:
    dataset_id, job = pipeline.upload_and_run(fixture_bytes("transactions_small_valid.csv"))
    assert job["status"] == "succeeded"
    return ImportedGraph(pipeline, job["resulting_graph_id"], dataset_id)


EDGES = csv_edges()


# ---- graph records -----------------------------------------------------------------------------


def test_a_graph_record_can_be_read_and_listed(imported: ImportedGraph) -> None:
    graph = imported.ok()
    assert graph["graph_id"] == imported.graph_id
    assert graph["dataset_id"] == str(imported.dataset_id)
    assert (graph["node_count"], graph["edge_count"]) == (8, 40)
    assert graph["construction_config"]["self_transfer_policy"] == "reject"

    listing = imported.pipeline.client.get(
        "/api/v1/graphs",
        headers=imported.pipeline.headers,
        params={"dataset_id": graph["dataset_id"]},
    ).json()
    assert [item["graph_id"] for item in listing["items"]] == [imported.graph_id]
    assert listing["page"]["total_item_count"] == 1


def test_listing_for_another_dataset_is_empty(imported: ImportedGraph) -> None:
    listing = imported.pipeline.client.get(
        "/api/v1/graphs",
        headers=imported.pipeline.headers,
        params={"dataset_id": str(uuid.uuid4())},
    ).json()
    assert listing["items"] == [] and listing["page"]["total_item_count"] == 0


def test_an_unknown_graph_is_not_found_for_every_endpoint(imported: ImportedGraph) -> None:
    missing = uuid.uuid4()
    client, headers = imported.pipeline.client, imported.pipeline.headers
    for suffix, params in [
        ("", {}),
        ("/summary", {}),
        ("/nodes", {}),
        ("/edges", {}),
        ("/subgraph", {"center_account": "A"}),
    ]:
        response = client.get(f"/api/v1/graphs/{missing}{suffix}", headers=headers, params=params)
        assert response.status_code == 404, suffix
        assert response.json()["error_code"] == "RESOURCE_NOT_FOUND"


def test_a_malformed_graph_id_is_a_validation_error(imported: ImportedGraph) -> None:
    response = imported.pipeline.client.get(
        "/api/v1/graphs/not-a-uuid", headers=imported.pipeline.headers
    )
    assert response.status_code == 422


def test_any_authenticated_role_can_read_but_a_missing_token_cannot(
    imported: ImportedGraph, database_session: Session
) -> None:
    viewer, _ = create_user_with_password(database_session, role="viewer")
    url = f"/api/v1/graphs/{imported.graph_id}/summary"
    client = imported.pipeline.client
    assert client.get(url, headers=bearer(token_for(viewer.user_id))).status_code == 200
    assert client.get(url).status_code == 401


# ---- summary -----------------------------------------------------------------------------------


def test_summary_matches_statistics_computed_from_the_csv(imported: ImportedGraph) -> None:
    expected = compute_graph_summary(EDGES)
    body = imported.ok("/summary")
    assert body["graph_id"] == imported.graph_id
    assert body["node_count"] == expected.node_count == 8
    assert body["edge_count"] == expected.edge_count == 40
    assert body["parallel_edge_pair_count"] == expected.parallel_edge_pair_count
    assert body["weakly_connected_component_count"] == 1
    assert body["strongly_connected_component_count"] == expected.strongly_connected_component_count
    assert body["maximum_in_degree"] == expected.maximum_in_degree
    assert body["maximum_out_degree"] == expected.maximum_out_degree
    assert oracle_instant(body["earliest_transaction_at"]) == expected.earliest_transaction_at
    assert oracle_instant(body["latest_transaction_at"]) == expected.latest_transaction_at


def test_summary_is_refused_when_the_graph_exceeds_the_in_memory_limit(
    pipeline: Pipeline, make_client: ClientFactory
) -> None:
    dataset_id, job = pipeline.upload_and_run(fixture_bytes("transactions_small_valid.csv"))
    limited = Pipeline(
        pipeline.session, make_client(max_edges_loaded_for_analysis=10), pipeline.storage_root
    )
    limited.headers = pipeline.headers
    response = limited.client.get(
        f"/api/v1/graphs/{job['resulting_graph_id']}/summary", headers=pipeline.headers
    )
    assert response.status_code == 422
    assert response.json()["error_code"] == "QUERY_LIMIT_EXCEEDED"
    assert dataset_id  # the dataset itself is unharmed


# ---- edges -------------------------------------------------------------------------------------


def test_every_edge_is_returned_exactly_once_in_time_order(imported: ImportedGraph) -> None:
    items = imported.all_pages("/edges")
    assert [item["source_transaction_id"] for item in items] == [
        edge.source_transaction_id for edge in EDGES
    ]
    assert imported.ok("/edges", page_size=1)["page"]["total_item_count"] == 40


def test_edge_fields_are_exact(imported: ImportedGraph) -> None:
    by_id = {item["source_transaction_id"]: item for item in imported.all_pages("/edges")}
    assert by_id["T008"]["amount"] == "0.0001"
    assert by_id["T010"]["amount"] == "999999.9999"
    assert by_id["T011"]["amount"] == "1234567890123456.0000"
    assert by_id["T009"]["amount"] == "0.0000"
    assert by_id["T006"]["occurred_at"] == "2020-01-05T04:45:00Z"  # +05:30 converted to UTC
    assert by_id["T013"]["occurred_at"] == "2020-01-12T12:00:00Z"  # -12:00 converted to UTC
    assert by_id["T008"]["currency"] == "EUR"
    assert (by_id["T003"]["source_account"], by_id["T003"]["destination_account"]) == ("A", "B")


def test_parallel_edges_are_never_merged(imported: ImportedGraph) -> None:
    items = imported.all_pages("/edges", source_account="A", destination_account="B")
    assert [item["source_transaction_id"] for item in items] == [
        "T001",
        "T002",
        "T003",
        "T004",
        "T005",
    ]
    items = imported.all_pages("/edges", source_account="C", destination_account="B")
    assert [item["source_transaction_id"] for item in items] == ["T025", "T026"]  # same instant


def test_edge_filters_combine_and_unknown_accounts_give_an_empty_page(
    imported: ImportedGraph,
) -> None:
    only_source = imported.all_pages("/edges", source_account="A")
    assert len(only_source) == sum(1 for e in EDGES if e.source_account == "A")
    assert imported.ok("/edges", source_account="NOBODY")["items"] == []


def test_windows_are_half_open(imported: ImportedGraph) -> None:
    second = next(edge for edge in EDGES if edge.source_transaction_id == "T002")
    third = next(edge for edge in EDGES if edge.source_transaction_id == "T003")
    items = imported.all_pages(
        "/edges", window_start=iso(second.occurred_at), window_end=iso(third.occurred_at)
    )
    ids = [item["source_transaction_id"] for item in items]
    assert "T002" in ids  # start is inclusive
    assert "T003" not in ids  # end is exclusive
    expected = [
        e.source_transaction_id
        for e in EDGES
        if second.occurred_at <= e.occurred_at < third.occurred_at
    ]
    assert ids == expected


def test_consecutive_windows_partition_the_edges(imported: ImportedGraph) -> None:
    boundary = iso(datetime(2020, 2, 15, tzinfo=UTC))
    first = imported.all_pages("/edges", window_end=boundary)
    second = imported.all_pages("/edges", window_start=boundary)
    assert len(first) + len(second) == 40
    assert not {i["source_transaction_id"] for i in first} & {
        i["source_transaction_id"] for i in second
    }


@pytest.mark.parametrize(
    ("window", "field"),
    [
        (
            {"window_start": "2020-02-01T00:00:00Z", "window_end": "2020-02-01T00:00:00Z"},
            "window_end",
        ),
        (
            {"window_start": "2020-03-01T00:00:00Z", "window_end": "2020-02-01T00:00:00Z"},
            "window_end",
        ),
        ({"window_start": "2020-02-01T00:00:00"}, "window_start"),  # no timezone
        ({"window_end": "2020-02-01T00:00:00"}, "window_end"),
    ],
)
def test_an_invalid_window_is_rejected_by_every_windowed_endpoint(
    imported: ImportedGraph, window: dict[str, str], field: str
) -> None:
    for suffix, extra in [("/edges", {}), ("/nodes", {}), ("/subgraph", {"center_account": "A"})]:
        response = imported.get(suffix, **window, **extra)
        assert response.status_code == 422, suffix
        body = response.json()
        assert body["error_code"] == "VALIDATION_FAILED"
        assert field in [f["field_name"] for f in body["invalid_fields"]]


def test_a_garbled_timestamp_is_a_validation_error(imported: ImportedGraph) -> None:
    assert imported.get("/edges", window_start="yesterday").status_code == 422


@pytest.mark.parametrize("params", [{"page_number": 0}, {"page_size": 0}, {"page_size": 201}])
def test_paging_limits_are_enforced(imported: ImportedGraph, params: dict[str, int]) -> None:
    assert imported.get("/edges", **params).status_code == 422


def test_a_page_beyond_the_end_is_empty_not_an_error(imported: ImportedGraph) -> None:
    body = imported.ok("/edges", page_number=99, page_size=50)
    assert body["items"] == [] and body["page"]["total_item_count"] == 40


# ---- nodes -------------------------------------------------------------------------------------


def expected_degrees(edges: list[TemporalEdge]) -> dict[str, tuple[int, int]]:
    incoming = Counter(e.destination_account for e in edges)
    outgoing = Counter(e.source_account for e in edges)
    return {a: (incoming[a], outgoing[a]) for a in sorted(set(incoming) | set(outgoing))}


def test_node_degrees_match_the_csv_and_the_handshake_identity_holds(
    imported: ImportedGraph,
) -> None:
    items = imported.all_pages("/nodes", page_size=3)
    got = {i["external_account_id"]: (i["in_degree"], i["out_degree"]) for i in items}
    assert got == expected_degrees(EDGES)
    assert [i["external_account_id"] for i in items] == sorted(got)  # ordered by id
    assert sum(i["in_degree"] for i in items) == sum(i["out_degree"] for i in items) == 40


def test_node_degrees_count_only_edges_inside_the_window(imported: ImportedGraph) -> None:
    start, end = datetime(2020, 2, 1, tzinfo=UTC), datetime(2020, 3, 1, tzinfo=UTC)
    in_window = [e for e in EDGES if start <= e.occurred_at < end]
    items = imported.all_pages("/nodes", window_start=iso(start), window_end=iso(end))
    assert {
        i["external_account_id"]: (i["in_degree"], i["out_degree"]) for i in items
    } == expected_degrees(in_window)


def test_accounts_without_activity_in_the_window_are_left_out(imported: ImportedGraph) -> None:
    body = imported.ok("/nodes", window_start="2021-01-01T00:00:00Z")
    assert body["items"] == [] and body["page"]["total_item_count"] == 0


# ---- subgraph ----------------------------------------------------------------------------------


def subgraph_expectation(center: str, hops: int, limit: int, edges: list[TemporalEdge]) -> Any:
    return extract_neighbourhood(edges, center, hop_count=hops, maximum_nodes_returned=limit)


@pytest.mark.parametrize(("center", "hops"), [("A", 1), ("A", 2), ("H", 1), ("E", 3)])
def test_subgraph_matches_the_engine_on_the_csv(
    imported: ImportedGraph, center: str, hops: int
) -> None:
    expected = subgraph_expectation(center, hops, 500, EDGES)
    body = imported.ok("/subgraph", center_account=center, hop_count=hops)
    assert [n["external_account_id"] for n in body["nodes"]] == list(expected.accounts)
    assert [e["source_transaction_id"] for e in body["edges"]] == [
        e.source_transaction_id for e in expected.edges
    ]
    assert body["is_truncated"] is False


def test_subgraph_node_degrees_count_edges_inside_the_subgraph(imported: ImportedGraph) -> None:
    body = imported.ok("/subgraph", center_account="A", hop_count=1)
    inside = expected_degrees(
        [
            EDGES[i]
            for i in range(len(EDGES))
            if EDGES[i].source_transaction_id in {e["source_transaction_id"] for e in body["edges"]}
        ]
    )
    for node in body["nodes"]:
        assert (node["in_degree"], node["out_degree"]) == inside.get(
            node["external_account_id"], (0, 0)
        )


def test_subgraph_respects_the_node_limit_and_says_so(imported: ImportedGraph) -> None:
    body = imported.ok("/subgraph", center_account="A", hop_count=3, maximum_nodes_returned=3)
    assert len(body["nodes"]) == 3 and body["is_truncated"] is True
    assert body["nodes"][0]["external_account_id"] == "A"


def test_subgraph_of_an_unknown_account_is_not_found(imported: ImportedGraph) -> None:
    response = imported.get("/subgraph", center_account="NOBODY")
    assert response.status_code == 404
    assert response.json()["error_code"] == "RESOURCE_NOT_FOUND"


def test_a_known_account_with_no_activity_in_the_window_is_returned_alone(
    imported: ImportedGraph,
) -> None:
    body = imported.ok("/subgraph", center_account="A", window_start="2021-01-01T00:00:00Z")
    assert body["nodes"] == [{"external_account_id": "A", "in_degree": 0, "out_degree": 0}]
    assert body["edges"] == [] and body["is_truncated"] is False


@pytest.mark.parametrize(
    "params",
    [
        {"hop_count": 0},
        {"hop_count": 4},
        {"maximum_nodes_returned": 0},
        {"maximum_nodes_returned": 2001},
    ],
)
def test_subgraph_limits_are_enforced(imported: ImportedGraph, params: dict[str, int]) -> None:
    assert imported.get("/subgraph", center_account="A", **params).status_code == 422


def test_subgraph_is_refused_when_the_window_exceeds_the_in_memory_limit(
    pipeline: Pipeline, make_client: ClientFactory
) -> None:
    _, job = pipeline.upload_and_run(fixture_bytes("transactions_small_valid.csv"))
    client = make_client(max_edges_loaded_for_analysis=10)
    url = f"/api/v1/graphs/{job['resulting_graph_id']}/subgraph"
    refused = client.get(url, headers=pipeline.headers, params={"center_account": "A"})
    assert refused.status_code == 422 and refused.json()["error_code"] == "QUERY_LIMIT_EXCEEDED"
    # Narrowing the window brings it under the limit.
    narrowed = client.get(
        url,
        headers=pipeline.headers,
        params={
            "center_account": "A",
            "window_start": "2020-03-01T00:00:00Z",
            "window_end": "2020-03-11T00:00:00Z",
        },
    )
    assert narrowed.status_code == 200
