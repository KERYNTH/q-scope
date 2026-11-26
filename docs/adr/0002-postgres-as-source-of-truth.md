# ADR-0002: PostgreSQL as source of truth

**Status:** Proposed

## Context
Financial amounts require exactness, transactions require integrity, provenance and reproducibility are research requirements.

## Decision
PostgreSQL 16 stores users, datasets, accounts, transactions, graph metadata, jobs and audit logs. Amounts use `NUMERIC(20,4)`, timestamps `TIMESTAMPTZ` (UTC). Schema evolves only through Alembic migrations. Uploaded original files live in file storage, referenced by SHA-256.

## Alternatives
- Graph database (Neo4j): no evidence yet that traversal queries are the bottleneck; adds operational and licensing considerations. Revisit after profiling.
- Files/Parquet only: weak integrity, access control and audit.

## Consequences
+ Strong constraints (uniqueness, foreign keys, checks). + Familiar tooling.
− Deep multi-hop traversals are done in Python on bounded subsets, not in SQL.
