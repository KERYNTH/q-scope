# ADR-0003: Event-based directed temporal multigraph

**Status:** Proposed

## Context
Topics 1–2 define G_T = (V, E) with events e_i = (u_i, v_i, a_i, t_i, c_i). Repeated transfers between the same accounts are meaningful.

## Decision
- Vertices = accounts. Edges = individual transaction events, never aggregated in storage.
- Parallel edges are preserved; each edge keeps its transaction identity.
- Aggregated "visual" edges are a presentation concern only and always expose their underlying transaction ids.
- Time windows are half-open `[window_start, window_end)`.
- Time-respecting paths default to **strictly** increasing timestamps; the strictness is an explicit request parameter (open question U2).

## Alternatives
- Snapshot sequence: loses event identity and ordering within a snapshot.
- Aggregated weighted edges: destroys provenance needed for candidate evidence.

## Consequences
+ Faithful to the mathematical model; candidates can reference original transactions.
− Larger graphs for visualisation; mitigated by bounded server-side queries.
