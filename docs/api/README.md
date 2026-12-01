# API contract

The contract is split into small files by resource so it stays readable as the API grows.
**Edit only `docs/api/src/`.** It is the only committed copy of the contract. Everything else is
generated from it and is not committed.

```
docs/api/
  src/                       <- edit here (source of truth, committed)
    openapi.yaml             root: info, servers, security, tags, and a $ref per path/component
    paths/<resource>/*.yaml  one file per URL (e.g. paths/datasets/upload.yaml)
    components/
      schemas/<resource>/*.yaml   one file per schema; the file name IS the schema name
      parameters/*.yaml  responses/*.yaml
  redocly.yaml               lint rules (strict: warnings fail)
  dist/                      generated, git-ignored: single-file bundle and HTML reference
```

Who reads the contract:
- **Backend contract test** reads `src/` directly and checks that every implemented route and
  operation id is listed.
- **Frontend types** (`frontend/src/types/apiSchema.d.ts`, git-ignored) are generated from `src/`
  by `openapi-typescript`. `npm run typecheck` and `npm run build` regenerate them first.
- **Single-file copy** for tools that need one document (Postman, code generators): `make api-bundle`
  writes `docs/api/dist/openapi.yaml`.

## Workflow
1. Edit or add files under `docs/api/src/`.
   - New endpoint: add `paths/<resource>/<name>.yaml` and list it in `src/openapi.yaml` under `paths:`.
   - New schema/parameter: add `components/schemas/<resource>/<Name>.yaml`, list it under
     `components.schemas` in `src/openapi.yaml`, and `$ref` it by relative path from other files.
2. `make api-lint` (strict contract lint).
3. `make types` (regenerates the frontend API types; they are not committed).
4. `make check` (lint, backend and frontend tests).
5. Commit only `src/`.

CI runs the same lint and tests, and the frontend job generates the types before it type-checks,
so a contract change that breaks the frontend fails the build.

## Reading the API
- `make api-docs` builds `docs/api/dist/api-reference.html` (open it in a browser).
- With the stack running, interactive Swagger is at `http://localhost:<port>/docs`.

## Conventions
JSON fields `snake_case`; timestamps ISO-8601 UTC; money as decimal strings; errors are RFC 9457
problem+json with a stable `error_code` (see `components/schemas/common/ProblemDetails.yaml`).
