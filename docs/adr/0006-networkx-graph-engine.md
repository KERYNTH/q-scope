# ADR-0006: NetworkX as the initial graph engine

**Status:** Proposed

## Context
Need correct, readable graph algorithms for research; scale is small (synthetic, bounded subsets).

## Decision
Use `networkx.MultiDiGraph` inside the pure `graph/` module. Edges are keyed by transaction id. Temporal algorithms (window filtering, time-respecting paths, reachability) are implemented in `graph/temporal/` and tested against brute-force definitions. The module exposes its own small interface so the engine can be replaced (e.g., igraph, rustworkx) without touching services.

## Alternatives
igraph/rustworkx (faster, less ergonomic), graph DB (see ADR-0002).

## Consequences
+ Readable, well-documented, easy to verify. − Memory/CPU limits on large graphs; profile before optimising.
