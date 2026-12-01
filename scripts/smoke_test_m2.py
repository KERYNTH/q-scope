"""End-to-end check of the running stack using only the public API.

    SMOKE_EMAIL=you@example.com SMOKE_PASSWORD=... make smoke

It logs in, uploads the test fixtures, lets the worker process them, checks the exact counts, the
graph endpoints (summary, nodes, edges, subgraph, temporal view, reachability, paths) and
rejection reasons, re-processes to prove nothing is duplicated, and deletes what it created.
The password is read from the environment, never from the command line or a file.

Run it against a development stack with a real user (see `make create-user`). It creates and
deletes its own datasets; it does not touch yours. It leaves audit-log entries, which are
append-only by design.
"""

import os
import sys
import time
import uuid
from pathlib import Path

import httpx

BASE_URL = os.environ.get("SMOKE_BASE_URL", "http://localhost:8000/api/v1")
FIXTURES = Path(__file__).resolve().parent.parent / "backend" / "tests" / "fixtures"
POLL_TIMEOUT_SECONDS = 90
EXPECTED_ERROR_CODES = {
    "INVALID_DECIMAL", "NEGATIVE_AMOUNT", "INVALID_TIMESTAMP", "INVALID_CURRENCY",
    "SELF_TRANSFER", "MISSING_VALUE", "DUPLICATE_TRANSACTION_ID",
}

failures: list[str] = []
created_dataset_ids: list[str] = []


def check(description: str, condition: bool, detail: str = "") -> None:
    print(f"  [{'ok' if condition else 'FAIL'}] {description}" + (f"  ({detail})" if detail and not condition else ""))
    if not condition:
        failures.append(description)


def wait_for_job(client: httpx.Client, job_id: str) -> dict:
    deadline = time.monotonic() + POLL_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        job = client.get(f"/jobs/{job_id}").json()
        if job["status"] in ("succeeded", "failed"):
            return job
        time.sleep(1)
    raise SystemExit(f"Job {job_id} did not finish within {POLL_TIMEOUT_SECONDS} s. Is the worker running?")


def new_dataset(client: httpx.Client, fixture_name: str) -> str:
    name = f"smoke-{uuid.uuid4().hex[:8]}"
    created = client.post("/datasets", json={"name": name})
    created.raise_for_status()
    dataset_id = created.json()["dataset_id"]
    created_dataset_ids.append(dataset_id)
    uploaded = client.post(
        f"/datasets/{dataset_id}/upload",
        files={"file": (fixture_name, (FIXTURES / fixture_name).read_bytes(), "text/csv")},
    )
    uploaded.raise_for_status()
    return dataset_id


def process(client: httpx.Client, dataset_id: str) -> dict:
    queued = client.post(f"/datasets/{dataset_id}/process")
    queued.raise_for_status()
    return wait_for_job(client, queued.json()["job_id"])


def main() -> int:
    email, password = os.environ.get("SMOKE_EMAIL"), os.environ.get("SMOKE_PASSWORD")
    if not email or not password:
        print("Set SMOKE_EMAIL and SMOKE_PASSWORD (an existing researcher or admin; see `make create-user`).")
        return 2

    with httpx.Client(base_url=BASE_URL, timeout=30) as client:
        print(f"Smoke test against {BASE_URL}")
        health = client.get("/health")
        check("API is healthy", health.status_code == 200, health.text)

        login = client.post("/auth/login", json={"email": email, "password": password})
        if login.status_code != 200:
            print(f"Login failed ({login.status_code}). Check SMOKE_EMAIL / SMOKE_PASSWORD.")
            return 2
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"

        try:
            print("1. Valid file")
            valid_id = new_dataset(client, "transactions_small_valid.csv")
            first = process(client, valid_id)
            check("job succeeded", first["status"] == "succeeded", str(first.get("failure_message")))
            check("40 rows read, 40 accepted, 0 rejected",
                  (first["total_row_count"], first["accepted_transaction_count"], first["rejected_row_count"]) == (40, 40, 0))
            check("a graph was recorded", first["resulting_graph_id"] is not None)
            dataset = client.get(f"/datasets/{valid_id}").json()
            check("dataset is ready", dataset["status"] == "ready", dataset["status"])

            print("2. Processing the same dataset again changes nothing")
            second = process(client, valid_id)
            check("second job succeeded", second["status"] == "succeeded")
            check("same graph reused", second["resulting_graph_id"] == first["resulting_graph_id"])
            check("same counts", second["accepted_transaction_count"] == 40)

            print("3. Graph endpoints answer from the imported data")
            graph = f"/graphs/{first['resulting_graph_id']}"
            record = client.get(graph).json()
            check("graph record: 8 accounts, 40 transactions",
                  (record["node_count"], record["edge_count"]) == (8, 40), str(record))
            summary = client.get(f"{graph}/summary").json()
            check("summary: one weakly connected component", summary["weakly_connected_component_count"] == 1)
            nodes = client.get(f"{graph}/nodes", params={"page_size": 200}).json()
            check("nodes: degrees add up to 40 in and 40 out",
                  (sum(n["in_degree"] for n in nodes["items"]), sum(n["out_degree"] for n in nodes["items"])) == (40, 40))
            edges = client.get(f"{graph}/edges", params={"source_account": "A", "destination_account": "B"}).json()
            check("edges: the 5 parallel A to B transactions are all returned", edges["page"]["total_item_count"] == 5)
            subgraph = client.get(f"{graph}/subgraph", params={"center_account": "A", "hop_count": 1}).json()
            check("subgraph: the center comes first", subgraph["nodes"][0]["external_account_id"] == "A")
            window = {"window_start": "2020-01-01T00:00:00Z", "window_end": "2020-05-01T00:00:00Z"}
            temporal = client.get(f"{graph}/temporal", params={**window, "bucket": "month"}).json()
            check("temporal: month buckets cover all 40 transactions",
                  sum(b["transaction_count"] for b in temporal["activity_buckets"]) == temporal["edge_count_in_window"] == 40)
            reach = client.get(f"{graph}/reachability", params={"source_account": "A"}).json()
            check("reachability: the source comes first with no arrival time",
                  reach["reachable_accounts"][0] == {"external_account_id": "A", "earliest_arrival_at": None})
            paths = client.get(f"{graph}/paths", params={"from_account": "A", "to_account": "B", "path_kind": "simple"})
            check("paths: A to B has time-respecting paths", paths.status_code == 200 and len(paths.json()["paths"]) > 0)
            bad_window = client.get(f"{graph}/temporal", params={"window_start": window["window_end"], "window_end": window["window_start"]})
            check("a reversed window is refused with 422", bad_window.status_code == 422, str(bad_window.status_code))

            print("4. File with every kind of problem")
            errors_id = new_dataset(client, "transactions_with_errors.csv")
            job = process(client, errors_id)
            check("job succeeded (bad rows rejected, good rows imported)", job["status"] == "succeeded")
            check("14 read, 3 accepted, 11 rejected",
                  (job["total_row_count"], job["accepted_transaction_count"], job["rejected_row_count"]) == (14, 3, 11))
            page = client.get(f"/jobs/{job['job_id']}/validation-errors", params={"page_size": 200}).json()
            check("13 validation issues listed", page["page"]["total_item_count"] == 13, str(page["page"]))
            check("every rule is represented", {i["error_code"] for i in page["items"]} == EXPECTED_ERROR_CODES)

            print("5. Unacceptable content is refused at upload")
            refused_id = client.post("/datasets", json={"name": f"smoke-{uuid.uuid4().hex[:8]}"}).json()["dataset_id"]
            created_dataset_ids.append(refused_id)
            png = client.post(f"/datasets/{refused_id}/upload",
                              files={"file": ("innocent.csv", b"\x89PNG\r\n\x1a\n\x00\x00", "text/csv")})
            check("PNG disguised as CSV gets 415", png.status_code == 415, str(png.status_code))
        finally:
            print("Cleaning up")
            for dataset_id in created_dataset_ids:
                deleted = client.delete(f"/datasets/{dataset_id}")
                check(f"deleted {dataset_id[:8]}", deleted.status_code == 204, str(deleted.status_code))

    print()
    if failures:
        print(f"{len(failures)} check(s) FAILED:")
        for description in failures:
            print(f"  - {description}")
        return 1
    print("All smoke checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
