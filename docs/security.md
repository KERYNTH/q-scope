# Security design (v0.1)

Status: draft for approval. Scope: synthetic or authorised data only. Not approved for production banking data without a formal review.

## Assets
Uploaded datasets, transaction records, credentials/tokens, audit logs.

## Threats (STRIDE-lite) and mitigations
| Threat | Example | Mitigation |
|---|---|---|
| Spoofing | Credential stuffing | argon2id, login rate limit, generic error messages, audit failed logins |
| Tampering | Alter audit logs or imported data | Append-only trigger on `audit_logs` (ADR-0008, implemented in M2a); least-privilege DB roles planned; imported rows immutable by API; checksums |
| Repudiation | "I never deleted it" | Audit event for each state change with actor |
| Information disclosure | Reading another user's dataset by ID (BOLA) | Server-side ownership check in every service; 404 for inaccessible resources; tests |
| Denial of service | Huge upload, huge graph query | Upload size limit, row limit, page_size and node/edge caps, query timeouts |
| Elevation of privilege | Viewer writes | `require_role` dependency + service-level checks; permission matrix tests |

OWASP API Top 10 mapping: BOLA (ownership checks), broken authentication (JWT expiry, argon2), property-level exposure (explicit response schemas, no ORM leakage), unrestricted resource consumption (limits), function-level authorisation (role matrix), security misconfiguration (restricted CORS, no debug in prod config), improper inventory (versioned API, single OpenAPI contract).

## Roles and permissions
Single shared workspace in v0.1.

| Operation | admin | researcher | viewer |
|---|---|---|---|
| Login, read own profile | ✔ | ✔ | ✔ |
| Create dataset / upload / process | ✔ | ✔ (own) | ✖ |
| Delete dataset | ✔ | ✔ (own) | ✖ |
| Read datasets, jobs, graphs | ✔ | ✔ | ✔ |
| Create users (CLI script only in v0.1) | ✔ | ✖ | ✖ |
Deny by default: any endpoint without an explicit rule is rejected.

## Upload handling rules
1. Only `text/csv` content; content sniffed (valid UTF-8, delimiter-consistent rows), not extension-based.
2. Max file size (default 50 MB) and max rows (default 1,000,000), configurable.
3. Stored under a generated storage key outside any web-served path; original name kept as display text only.
4. SHA-256 computed and stored; original never modified.
5. Parsed with a strict CSV parser; cells are never evaluated. Values beginning `= + - @` are stored as text and must be escaped if ever exported to spreadsheets.
6. Parsing runs in the worker, not the request thread.
7. Archives (zip/gz) unsupported in v0.1.

## Secrets and configuration
All secrets via environment variables; `.env.example` has placeholders only; `.env` is git-ignored. JWT signing key required at startup (app refuses to start with default/empty key outside development).

## Audit events (v0.1)
`user.login` (success/failure), `dataset.create`, `dataset.upload`, `dataset.delete`, `job.start`, `job.finish`, `graph.build`.

## Security tests (required before M2 and M3 sign-off)
Unauthenticated → 401; cross-owner access → 404; viewer write → 403; oversized/non-CSV upload rejected; audit rows immutable; error responses contain no stack traces.

## Implemented in M2b (authentication, authorisation, audit)
- **Passwords:** argon2id (`argon2-cffi` defaults, review before real deployment); minimum 12 and maximum 1024 characters; hashes upgraded transparently at login when parameters change. Passwords are never logged, stored in the audit log, echoed in validation errors, or accepted as command-line arguments.
- **Login:** wrong password, unknown email and inactive account return the same 401 body, and the unknown-email path still performs a hash verification so timing does not reveal which emails exist. Email matching is case-insensitive.
- **Throttling:** failed logins are counted from the audit log. 5 failures per email or 20 per IP address within 15 minutes produce 429 (`RATE_LIMITED`, with `Retry-After`) until the window passes. The client address is the direct peer address; `X-Forwarded-For` is deliberately not trusted (revisit when deployed behind a proxy).
- **Tokens:** JWT HS256, 15 minutes, claims `sub iss aud iat exp` only. Expiry, issuer, audience and all required claims are verified; `alg: none` and tokens signed with another key are rejected. The role is NOT in the token: user and role are read from the database on every request, so deactivation and role changes take effect immediately.
- **Authorisation:** deny by default. `get_current_user` guards every route except those listed as public in `tests/integration/test_route_security.py` (`GET /health`, `POST /auth/login`); a test walks every operation in the generated OpenAPI schema and fails if any other route answers without a token. `require_role(...)` returns 403 and writes an `authorization.check` / `denied` audit event.
- **Audit events so far:** `user.login` (success, failure, denied), `user.create`, `authorization.check` (denied). Failure and denial events are committed before the error is returned, so they survive request rollback.
- **Operator tooling:** users are created only with `make create-user` / `make create-admin` (hidden password prompt, or an environment variable for automation). There is no public sign-up.
- **Production guard:** the application refuses to start in production with the placeholder signing key or a key shorter than 32 characters.

## Implemented in M2c (datasets and upload)
- **Authentication before the body.** The upload handler reads the multipart body itself, after the authentication and role checks have run. FastAPI would otherwise read the whole body first, letting an anonymous client make the server buffer a large file before being told 401 (ADR-0009).
- **Size limits at two levels.** A middleware refuses a declared `Content-Length` above the limit and cuts off a streamed or falsely-declared body as soon as it exceeds it (upload route: file limit + 1 MiB envelope, default 50 MB; every other route: 1 MiB). The storage layer enforces the exact file limit again while streaming. Both answer 413 and leave no file behind.
- **Content inspected, never trusted.** The first 64 KiB is checked: not empty, no NUL or other binary control bytes, valid UTF-8 (BOM tolerated, a character cut at the end of the sample tolerated), a header row with at least two distinct non-empty column names (a one-column header usually means the wrong delimiter), and consistent column counts over the first 50 rows. Failures answer 415. The file name and declared content type are ignored for this decision.
- **Column mapping validated.** Unknown fields, missing required fields, blank names, two fields sharing one column, and mapped columns absent from the header are all reported together (422, per-field). Matching is exact and case-sensitive.
- **Generated storage names.** Files are stored as `<32 hex>.csv` under a directory outside any web-served path. The uploaded name is only a cleaned display label (directory parts, control characters and anything beyond 255 characters removed) and is never used in a path. Storage keys are validated against a strict pattern before use, so a key like `../x` cannot escape the directory.
- **Atomic and clean.** A file is written to a temporary name and renamed into place when complete. Any failure after storing (rejected content, bad mapping, database error) removes the file and leaves the dataset unchanged and retryable.
- **One file per dataset.** Upload is only allowed while the dataset is `created` (409 otherwise); the check is repeated under a row lock so two simultaneous uploads cannot both succeed.
- **Authorisation (shared workspace).** Everyone authenticated can read datasets. Creating requires admin or researcher. Uploading and deleting additionally require being the owner or an admin, enforced in the service and not only the router; a refused attempt is answered 403 and written to the audit log as `authorization.check` / `denied`. A dataset with a queued or running job cannot be deleted (409).
- **Cells are never evaluated.** Values beginning with `=`, `+`, `-` or `@` are stored as text. They must be escaped if the data is ever exported to a spreadsheet.
- **Audit events added:** `dataset.create`, `dataset.upload` (size, SHA-256, display name), `dataset.delete`.
- **Not yet done:** row-count limit and per-row validation happen when the file is processed (M2d); stale temporary files and orphaned stored files are not cleaned up automatically (a scheduled cleanup is a known follow-up).

## Implemented in M2d (import and worker)
- **The file is untrusted at every stage.** Upload inspected only the first 64 KiB, so the worker validates the whole file again: invalid UTF-8 anywhere, an overlong row, or a row limit breach (default 1,000,000 rows) fails the job with a safe message and imports nothing.
- **No silent coercion.** Amounts are parsed as exact decimals (never floats) and anything that cannot be represented exactly is rejected, not rounded. Timestamps in ambiguous formats are rejected, not guessed. Account and transaction ids are stored exactly as written.
- **All-or-nothing imports.** Accounts, transactions, the graph record, the validation issues and the status changes are written in one database transaction. A failure rolls everything back; the job is then marked failed in a separate small transaction. Unexpected errors are logged on the server with their traceback, but the user only ever sees a generic message, so file paths and internals never leak.
- **Idempotent.** Inserts use the database's uniqueness rules (`ON CONFLICT DO NOTHING`), so processing a dataset again adds nothing and the identical graph is reused.
- **Queue safety.** One active job per dataset is enforced by a partial unique index and a row lock (simultaneous requests: exactly one is queued, the rest get 409). Workers claim jobs with `FOR UPDATE SKIP LOCKED`, so several workers never run the same job. A job left running by a dead worker is failed after 15 minutes at the next worker start, unblocking its dataset.
- **Authorisation.** Queueing a job uses the same owner-or-admin policy as upload (one shared class, `DatasetAccessPolicy`). Anyone authenticated can read jobs and their validation errors (shared workspace).
- **Audit events added:** `job.queue` (API), `job.start`, `job.finish` (success or failure, with counts) and `graph.build` (worker). Worker events are recorded against the user who requested the job.
- **Resource use.** A measured run on a synthetic 1,000,000-row file took about 13 s to read and validate and peaked near 870 MB of memory, excluding database insertion time (not measured). The 50 MB upload limit already keeps typical files below that size. Set a memory limit on the worker container in any real deployment.
- **Not yet done:** malware scanning, a scheduled cleanup of orphaned files, and measured end-to-end timing of the database insert at very large sizes (known follow-ups).
