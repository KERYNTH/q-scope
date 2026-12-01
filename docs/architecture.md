# Architecture (v0.1)

Status: draft for approval. Decisions are recorded in [adr/](adr/).

## 1. Context

```mermaid
flowchart LR
    researcher[Researcher / Viewer / Admin] -->|HTTPS| frontend[Frontend SPA]
    frontend -->|REST /api/v1| backend[Backend API]
    backend --> database[(PostgreSQL)]
    backend --> file_storage[(Upload storage)]
    worker[Worker process] --> database
    worker --> file_storage
```

## 2. Containers (Docker Compose)

| Container | Responsibility |
|---|---|
| `frontend` | React + TypeScript SPA. Talks only to the REST API. |
| `backend` | FastAPI application: authentication, authorisation, API, use cases. |
| `worker` | Same codebase as backend, different entry point. Polls `processing_jobs`, runs import and graph construction. |
| `database` | PostgreSQL 16, source of truth (ADR-0002). |

Redis/Celery, graph databases and message brokers are deliberately absent (ADR-0004).

## 3. Backend module structure and dependency rule

```
backend/app/
  api/            HTTP only: routers, request parsing, response serialisation
    v1/
  services/       Use cases (UploadDatasetService, StartProcessingJobService, ...)
  repositories/   All SQL. One repository per aggregate.
  models/         SQLAlchemy ORM classes (no logic)
  schemas/        Pydantic request/response schemas
  core/           Configuration, security primitives, logging
  ingestion/      PURE domain: parse, validate, normalise transactions
  graph/          PURE domain: construction, algorithms, temporal
  workers/        Job-polling loop; calls services
```

Allowed dependencies (arrow = "may import"):

```mermaid
flowchart TD
    api --> services
    api --> schemas
    services --> repositories
    services --> ingestion
    services --> graph
    services --> schemas
    repositories --> models
    workers --> services
    core
```

- `ingestion` and `graph` import **neither** FastAPI **nor** SQLAlchemy. They operate on plain dataclasses and Polars/NetworkX objects, so later research code (similarity, optimization) can reuse them.
- Enforced by an `import-linter` contract in CI (introduced in M1).

## 4. Data flow: upload to graph

```mermaid
sequenceDiagram
    participant U as User
    participant A as API
    participant S as Upload storage
    participant D as PostgreSQL
    participant W as Worker
    U->>A: POST /datasets
    A->>D: insert dataset (status=created)
    U->>A: POST /datasets/{id}/upload (CSV)
    A->>A: validate size, content type, sniff content
    A->>S: store file under generated name, record SHA-256
    A->>D: dataset status=uploaded, audit event
    U->>A: POST /datasets/{id}/process
    A->>D: insert processing_job (status=queued)
    A-->>U: 202 job_id
    W->>D: claim job (FOR UPDATE SKIP LOCKED)
    W->>S: read file
    W->>W: ingestion: validate + normalise
    W->>D: insert accounts, transactions, validation errors
    W->>W: graph: build and validate multigraph
    W->>D: insert graphs row, job status=succeeded
    U->>A: GET /jobs/{id} (poll)
    U->>A: GET /graphs/{id}/summary
```

## 5. Graph query strategy

The database is the source of truth. A graph is a versioned *recipe* (`graphs.construction_config`) over a dataset. Bounded queries (window, neighbourhood, path) are executed server-side; the browser never receives the full dataset. NetworkX graphs are built per request from SQL results for bounded subsets (M3), with hard caps on returned nodes/edges (see OpenAPI `limits`). Caching and optimised representations are deferred until profiling justifies them.

**As built in M3 (ADR-0011):** lists, edge pages, account degrees and activity histograms are answered by SQL (`GraphQueryRepository`). Questions that need an algorithm (summary components, neighbourhood, reachability, paths) load only the edges in the requested window into memory and call the pure `graph` module; if the window holds more than `QSCOPE_MAX_EDGES_LOADED_FOR_ANALYSIS` (default 200,000) transactions the answer is `422 QUERY_LIMIT_EXCEEDED` with advice to narrow the window, never a partial result. Window bounds must carry a timezone; an empty or reversed window is `422 VALIDATION_FAILED`. Any authenticated role may read graphs (shared workspace, U5).

## 6. Cross-cutting concerns

| Concern | Approach | Detail |
|---|---|---|
| Auth | First-party JWT, argon2, roles | [security.md](security.md), ADR-0005 |
| Errors | RFC 9457 problem+json with stable `error_code` | [api/src/openapi.yaml](api/src/openapi.yaml) |
| Audit | Append-only `audit_logs` | [data_model.md](data_model.md) |
| Config | Environment variables via pydantic-settings; none committed | [conventions.md](conventions.md) |
| Reproducibility | Lockfiles, deterministic ordering, config stored with each graph | [data_model.md](data_model.md) |

## 7. Extension points (documented, not built)

- `candidates` and `candidate_members` (provenance to transactions) — v0.1 M6.
- `experiments` — after the formulation is validated.
- Similarity/overlap services consume `graph` domain objects (Topic 3+).

## 8. Decision index

ADR-0001 modular monolith · 0002 Postgres source of truth · 0003 event-based temporal multigraph · 0004 Postgres job queue · 0005 first-party JWT · 0006 NetworkX · 0007 versioned REST · 0008 audit-log immutability via trigger · 0009 authenticate before reading upload bodies · 0010 hybrid ingestion · 0011 bounded in-memory graph algorithms.
