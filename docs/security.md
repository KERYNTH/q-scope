# Security design (v0.1)

Status: draft for approval. Scope: synthetic or authorised data only. Not approved for production banking data without a formal review.

## Assets
Uploaded datasets, transaction records, credentials/tokens, audit logs.

## Threats (STRIDE-lite) and mitigations
| Threat | Example | Mitigation |
|---|---|---|
| Spoofing | Credential stuffing | argon2id, login rate limit, generic error messages, audit failed logins |
| Tampering | Alter audit logs or imported data | Append-only trigger on `audit_logs` (ADR-0008, implemented in M2a); least-privilege DB roles planned (U9); imported rows immutable by API; checksums |
| Repudiation | "I never deleted it" | Audit event for each state change with actor |
| Information disclosure | Reading another user's dataset by ID (BOLA) | Server-side ownership check in every service; 404 for inaccessible resources; tests |
| Denial of service | Huge upload, huge graph query | Upload size limit, row limit, page_size and node/edge caps, query timeouts |
| Elevation of privilege | Viewer writes | `require_role` dependency + service-level checks; permission matrix tests |

OWASP API Top 10 mapping: BOLA (ownership checks), broken authentication (JWT expiry, argon2), property-level exposure (explicit response schemas, no ORM leakage), unrestricted resource consumption (limits), function-level authorisation (role matrix), security misconfiguration (restricted CORS, no debug in prod config), improper inventory (versioned API, single OpenAPI contract).

## Roles and permissions
Single shared workspace in v0.1 (open question U5).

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
- **Passwords:** argon2id (`argon2-cffi` defaults, review tracked as U10); minimum 12 and maximum 1024 characters; hashes upgraded transparently at login when parameters change. Passwords are never logged, stored in the audit log, echoed in validation errors, or accepted as command-line arguments.
- **Login:** wrong password, unknown email and inactive account return the same 401 body, and the unknown-email path still performs a hash verification so timing does not reveal which emails exist. Email matching is case-insensitive.
- **Throttling:** failed logins are counted from the audit log. 5 failures per email or 20 per IP address within 15 minutes produce 429 (`RATE_LIMITED`, with `Retry-After`) until the window passes. The client address is the direct peer address; `X-Forwarded-For` is deliberately not trusted (revisit when deployed behind a proxy).
- **Tokens:** JWT HS256, 15 minutes, claims `sub iss aud iat exp` only. Expiry, issuer, audience and all required claims are verified; `alg: none` and tokens signed with another key are rejected. The role is NOT in the token: user and role are read from the database on every request, so deactivation and role changes take effect immediately.
- **Authorisation:** deny by default. `get_current_user` guards every route except those listed as public in `tests/integration/test_route_security.py` (`GET /health`, `POST /auth/login`); a test walks every operation in the generated OpenAPI schema and fails if any other route answers without a token. `require_role(...)` returns 403 and writes an `authorization.check` / `denied` audit event.
- **Audit events so far:** `user.login` (success, failure, denied), `user.create`, `authorization.check` (denied). Failure and denial events are committed before the error is returned, so they survive request rollback.
- **Operator tooling:** users are created only with `make create-user` / `make create-admin` (hidden password prompt, or an environment variable for automation). There is no public sign-up.
- **Production guard:** the application refuses to start in production with the placeholder signing key or a key shorter than 32 characters.
