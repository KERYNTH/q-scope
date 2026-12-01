"""Shared helpers for tests of the graph endpoints: a CSV-based oracle and an imported graph."""

import csv
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx

from app.graph.models import TemporalEdge
from tests.pipeline_helpers import FIXTURES, Pipeline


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


EDGES = csv_edges()
