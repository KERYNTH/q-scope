# ADR-0004: Postgres-backed job queue

**Status:** Proposed (deviation from the original Redis + Celery draft)

## Context
v0.1 needs asynchronous import/graph construction with status polling, at low volume.

## Decision
A `processing_jobs` table is the queue. A separate worker process claims jobs with `SELECT ... FOR UPDATE SKIP LOCKED`, updates status (`queued → running → succeeded | failed`), and records timing and errors. Clients poll `GET /jobs/{job_id}`.

## Alternatives
- Redis + Celery: more moving parts (broker, serialization, extra container) with no current scale need.
- In-request processing: blocks requests, poor failure handling.

## Consequences
+ Transactional with data writes, no extra infrastructure, jobs auditable in the same DB.
− Polling latency; not for high throughput. The job interface is isolated in `workers/` so Celery/RQ can replace it later.
