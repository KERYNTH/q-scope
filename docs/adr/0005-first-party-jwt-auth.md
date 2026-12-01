# ADR-0005: First-party JWT authentication with RBAC

**Status:** Proposed (deviation from "identity provider from day one")

## Context
Need authentication and role-based access for a prototype with synthetic data; an external IdP adds setup without benefit yet.

## Decision
- Email + password login; passwords hashed with argon2id.
- Short-lived signed access tokens (15 minutes). No refresh tokens in v0.1 (re-login); revisit in hardening.
- Roles: `admin`, `researcher`, `viewer` (matrix in security.md).
- Authorisation is checked server-side on every resource operation (deny by default), including object-level ownership.
- Auth code isolated in `core/security.py` and an `AuthenticatedUser` dependency so an OIDC provider can replace it.

## Alternatives
- Hosted IdP / OIDC: preferred before any real deployment; postponed.
- fastapi-users: reasonable, but hides decisions we want explicit and tested.

## Consequences
+ Few dependencies, full control and test coverage. − We own credential handling; must follow OWASP ASVS authentication guidance and not be used for production data without review.

## Implementation notes (M2b)
Token claims are `sub iss aud iat exp`; the role is looked up from the database on each request instead of being embedded, trading one indexed query per request for immediate revocation. Login throttling reuses the audit log rather than adding a table. See `docs/security.md` for the full list of implemented controls.
