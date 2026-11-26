# ADR-0001: Modular monolith

**Status:** Proposed

## Context
Small team, research prototype, unknown final query patterns. Need independently testable modules without distributed-system overhead.

## Decision
One deployable backend codebase organised in layered modules with an enforced dependency rule (see architecture.md §3). The worker is the same codebase with a different entry point.

## Alternatives
- Microservices: higher integration and deployment cost, no demonstrated need.
- Single unstructured app: faster initially, but blurs boundaries and makes later extraction costly.

## Consequences
+ Simple deployment and debugging. + Boundaries can be extracted later.
− Discipline required; mitigated by import-linter in CI.
