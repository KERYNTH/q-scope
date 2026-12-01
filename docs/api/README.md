# API contract

The contract is split into small files by resource so it stays readable as the API grows.
**Edit only `docs/api/src/`.** `docs/api/openapi.yaml` is generated from it and is what the
backend contract test and the frontend type generator read.

```
docs/api/
  src/                       <- edit here (source of truth)
    openapi.yaml             root: info, servers, security, tags, and a $ref per path/component
    paths/<resource>/*.yaml  one file per URL (e.g. paths/datasets/upload.yaml)
    components/
      schemas/<resource>/*.yaml   one file per schema; the file name IS the schema name
      parameters/*.yaml  responses/*.yaml
  openapi.yaml               <- GENERATED single file (committed). Never edit by hand.
  redocly.yaml               lint rules (strict: warnings fail)
  scripts/check-bundle.mjs   fails when openapi.yaml is stale
  dist/                      generated HTML reference (git-ignored)
```

## Workflow
1. Edit or add files under `docs/api/src/`.
   - New endpoint: add `paths/<resource>/<name>.yaml` and list it in `src/openapi.yaml` under `paths:`.
   - New schema/parameter: add `components/schemas/<resource>/<Name>.yaml`, list it under
     `components.schemas` in `src/openapi.yaml`, and `$ref` it by relative path from other files.
2. `make api-bundle` (rebuilds `docs/api/openapi.yaml`).
3. `make types` (rebundles and regenerates `frontend/src/types/apiSchema.d.ts`).
4. `make check` (lint, stale-bundle check, backend and frontend tests).
5. Commit `src/`, `openapi.yaml` and the regenerated frontend types together.

CI fails if the bundle is stale or the lint finds a problem, so a hand edit to `openapi.yaml` cannot slip through.

## Reading the API
- `make api-docs` builds `docs/api/dist/api-reference.html` (open it in a browser).
- With the stack running, interactive Swagger is at `http://localhost:<port>/docs`.

## Conventions
JSON fields `snake_case`; timestamps ISO-8601 UTC; money as decimal strings; errors are RFC 9457
problem+json with a stable `error_code` (see `components/schemas/common/ProblemDetails.yaml`).
