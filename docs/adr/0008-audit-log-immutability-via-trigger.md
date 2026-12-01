# ADR-0008: Audit log immutability via database trigger

**Status:** Accepted (M2a). Follow-up: separate database roles.

## Context
`docs/security.md` requires the audit log to be append-only from the application's point of view and protected against alteration. Application code could in principle issue UPDATE or DELETE, and developers or future bugs could too.

## Decision
- Database triggers reject `UPDATE`, `DELETE` (row level) and `TRUNCATE` (statement level) on `audit_logs` for every database user, including the table owner. The error is SQLSTATE 23001 (`restrict_violation`), surfaced by SQLAlchemy as `IntegrityError`.
- The triggers are created by migration `0002` and removed by its downgrade. Tests prove each statement is rejected and that existing rows stay intact.
- Test cleanup is the only place that disables the triggers (`ALTER TABLE ... DISABLE TRIGGER USER`), inside one transaction, against the dedicated test database.

## Alternatives
- **Separate roles now** (migration user owns tables; application user has INSERT/SELECT only on `audit_logs`): stronger because a compromised application cannot drop a trigger, but needs role provisioning, a second credential and compose/CI changes. Deferred, not rejected: scheduled for the hardening step.
- **Application-level convention only:** no technical enforcement; rejected.
- **External log shipping / WORM storage:** appropriate for production, out of scope for v0.1.

## Consequences
+ Immediate, tested protection against accidental or buggy modification.
- A privileged database user can still drop the trigger, so this does not defend against a malicious superuser. That is why separate database roles remain a follow-up.
- Migrations or maintenance that need to delete audit rows must be a deliberate, reviewed exception.
