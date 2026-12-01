# ADR-0007: Contract-first, versioned REST API

**Status:** Proposed

## Context
Frontend and backend evolve separately; research reproducibility benefits from a stable, documented contract.

## Decision
- Paths under `/api/v1`. Breaking changes require `/api/v2`.
- `docs/api/openapi.yaml` is written first and is the source of truth. A backend test compares FastAPI's generated schema to it (differences fail CI). Frontend types are generated from it.
- Errors: RFC 9457 `application/problem+json` with a stable `error_code`.
- Collections use a common pagination envelope with `page_size` hard caps.
- Timestamps ISO-8601 UTC (`...Z`); money as decimal strings, never floats.

## Alternatives
GraphQL (flexible, but harder caps and authz per field), code-first OpenAPI (contract drifts silently).

## Layout (updated after M2b)
The contract is split into per-resource files under `docs/api/src/` and bundled by Redocly CLI (pinned in `docs/api/package.json`) into the single committed `docs/api/openapi.yaml` that the backend contract test and the frontend type generator read. Lint is strict, and CI fails when the bundle is stale. Details: `docs/api/README.md`.

## Consequences
+ Clear interface, generated clients, testable. − Contract edits are a deliberate, reviewed step.
