# Roadmap and tracked follow-ups

Status legend: **Done**, **Next**, **Planned**, **Deferred** (decided to postpone, with reason).

## v0.1 delivery
| Step | Scope | Status |
|---|---|---|
| M0 | Design documents, API contract, ADRs | Done |
| M1 | Foundation: backend, frontend shell, compose, CI | Done |
| M2a | Database schema, migrations, audit-log triggers | Done |
| M2b | Authentication, RBAC, audit events | Done |
| M2c | Datasets and secure upload | Done |
| M2d | Ingestion (Polars + exact Python parsing), job worker, import | In progress |
| M3a | Pure temporal multigraph engine (windows, summary, reachability, paths, neighbourhood, activity) | In progress |
| M3b | Graph read APIs (list, summary, nodes, edges, subgraph) | In progress |
| M3c | Temporal APIs (temporal view, paths, reachability) | Planned |
| M4-M6 | Frontend explorer, temporal UI, candidates, hardening | Planned |

## Tracked follow-ups (decided to do later)
| Item | Why deferred | Planned for | Reference |
|---|---|---|---|
| Separate least-privilege database roles (migration/owner vs application) | Adds role provisioning and another credential; triggers already give tested protection | M6 hardening | U9, ADR-0008 |
| Refresh tokens and session revocation | 15-minute access tokens are enough for a prototype | M6 hardening | U7 |
| Review job queue (Postgres table vs Redis/Celery) against real load | No evidence of need yet | After M3 profiling | ADR-0004 |
| Confirm Argon2id parameters against current OWASP/RFC 9106 guidance | Library defaults are acceptable for development | M2b / M6 | U10 |
| Verify IBM AMLSim licence file, output columns and labels; add a mapping | Secondary sources report Apache-2.0; file names and columns unverified | After M2d, once a sample is generated | U4 |
| Hosted identity provider (OIDC) | First-party JWT is simpler for v0.1 | Before any real deployment | ADR-0005 |
| Clean up stale partial uploads (storage `incoming/*.part`) and orphaned stored files (left if file removal fails after a dataset delete) | Rare, harmless, and unreferenced; needs a scheduled job | M6 hardening | ADR-0009 |
| Virus/malware scanning of uploaded files | Files are never executed or opened by other software in v0.1 | Before sharing data across users beyond this workspace | docs/security.md |
| Measure the database insert time and memory of a full 1,000,000-row import; consider COPY for speed | Validation alone was measured (13 s, 870 MB at 1M rows); the insert path is only tested at 20,000 rows | After M3, with real data | docs/security.md |
| Multi-currency handling | Currency is stored, not converted | Before comparing amounts across currencies | U3 |
