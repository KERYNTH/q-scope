# Engineering conventions

## Naming
- Names state intent and are not abbreviated: `window_start`, `source_account`, `maximum_nodes_returned`. Single letters only in documented math code, mapped in the glossary of `research/graph_model.md`.
- Python: modules/functions/variables `snake_case`; classes `PascalCase`; constants `UPPER_SNAKE`. Functions are verbs (`build_temporal_multigraph`, `filter_transactions_by_time_window`); booleans are predicates (`is_time_respecting_path`, `has_parallel_edges`); units in names (`timeout_seconds`).
- Schemas end with their role: `…CreateRequest`, `…Response`, `…Record`. Services end `…Service`, repositories `…Repository`.
- Database: tables plural snake_case, ORM classes singular. Primary keys `<entity>_id`. Constraints and indexes named explicitly (`uq_`, `ix_`, `fk_`, `ck_` prefixes).
- API: plural lowercase nouns; query parameters `snake_case`; JSON fields `snake_case`.
- TypeScript: components `PascalCase.tsx`, hooks `useCamelCase`, other files `camelCase.ts`; one component per file; folders by feature.
- No `utils/`, `helpers/`, `misc/`; folders are named by responsibility. Each package has a module docstring/README stating responsibility and allowed imports.

## Code
- Python 3.13, type hints everywhere, `mypy --strict` on `app/`; `ruff` for lint and format.
- TypeScript `strict: true`; eslint + prettier.
- Routers contain no business logic; repositories contain all SQL; `ingestion/` and `graph/` import no framework code (import-linter).
- No module-level mutable globals; dependencies via FastAPI `Depends`.
- Money: `Decimal`/`NUMERIC` only. Time: timezone-aware UTC only.
- Comments explain *why*; docstrings on public functions state inputs, outputs, and mathematical meaning where relevant.

## API contract
Contract-first (ADR-0007). Edit `docs/api/src/` only; nothing generated from it is committed (`make types` makes the frontend types). See `docs/api/README.md` for the workflow. A change to the API is not done until `make check` passes, which includes the strict contract lint.

## Testing
Unit (pure domain, no I/O) > integration (real PostgreSQL container) > few end-to-end. Property-based tests (`hypothesis`) for temporal semantics against brute-force definitions. Every bug fix adds a regression test.

## Git
- `main` is protected: changes land by pull request only.
- Branch names: `docs/<scope>`, `feature/<scope>-<description>`, `fix/<scope>-<description>`.
- Conventional Commits: `feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`, `ci:`.
- One phase = one branch = one PR = one tag. See [git_workflow.md](git_workflow.md).

## Definition of done (per step)
1. Code/docs match the approved contract (OpenAPI, data model).
2. Tests added and passing; lint and type checks clean.
3. Docs updated; ADR added if a decision changed.
4. Security checklist items for the step satisfied.
5. Verification steps for the milestone run and results reported honestly, including failures.
6. User approval before the next step.
