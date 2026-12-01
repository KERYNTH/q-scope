"""Bounded path search between two accounts, with or without respecting time."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from app.graph.models import Ordering, PathKind, TemporalEdge, edge_order_key

DEFAULT_MAXIMUM_SEARCH_STEPS = 1_000_000


@dataclass(frozen=True, slots=True)
class PathSearchResult:
    paths: tuple[tuple[TemporalEdge, ...], ...]  # each path is a list of edges, first hop first
    is_truncated: bool  # more paths may exist than were returned


def find_time_respecting_paths(
    edges: Iterable[TemporalEdge],
    from_account: str,
    to_account: str,
    *,
    ordering: Ordering | None,
    path_kind: PathKind,
    maximum_hops: int,
    maximum_paths_returned: int,
    maximum_search_steps: int = DEFAULT_MAXIMUM_SEARCH_STEPS,
) -> PathSearchResult:
    """Paths of 1..maximum_hops edges from `from_account` to `to_account`.

    ordering:   STRICT / NON_STRICT require the edge times to increase (or not decrease) along
                the path; None ignores time (a static path).
    path_kind:  SIMPLE never visits an account twice; WALK may, but uses each transaction at most
                once (a transaction happens once).

    Search is depth first over edges in (time, transaction id) order, so results are
    deterministic. It stops after `maximum_paths_returned` paths, or after
    `maximum_search_steps` edge expansions (a guard against exponential blow-up), and then
    reports is_truncated=True.
    """
    if from_account == to_account:
        raise ValueError("from_account and to_account must differ")
    if maximum_hops < 1 or maximum_paths_returned < 1:
        raise ValueError("maximum_hops and maximum_paths_returned must be at least 1")

    outgoing: dict[str, list[TemporalEdge]] = defaultdict(list)
    for edge in sorted(edges, key=edge_order_key):
        outgoing[edge.source_account].append(edge)

    found: list[tuple[TemporalEdge, ...]] = []
    steps_used = 0
    is_truncated = False
    current_path: list[TemporalEdge] = []
    visited_accounts = {from_account}
    used_transaction_ids: set[str] = set()

    def may_follow(edge: TemporalEdge) -> bool:
        if edge.source_transaction_id in used_transaction_ids:
            return False
        if path_kind is PathKind.SIMPLE and edge.destination_account in visited_accounts:
            return False
        if ordering is None or not current_path:
            return True
        previous_time = current_path[-1].occurred_at
        if ordering is Ordering.STRICT:
            return edge.occurred_at > previous_time
        return edge.occurred_at >= previous_time

    def explore(account: str) -> None:
        nonlocal steps_used, is_truncated
        for edge in outgoing.get(account, ()):
            if is_truncated:
                return
            if not may_follow(edge):
                continue
            steps_used += 1
            if steps_used > maximum_search_steps:
                is_truncated = True
                return
            current_path.append(edge)
            used_transaction_ids.add(edge.source_transaction_id)
            reached_target = edge.destination_account == to_account
            if reached_target:
                if len(found) == maximum_paths_returned:
                    is_truncated = True  # one more path exists than we were asked for
                else:
                    found.append(tuple(current_path))
            # A simple path ends on reaching the target; a walk may pass through it and return.
            keep_going = len(current_path) < maximum_hops and (
                path_kind is PathKind.WALK or not reached_target
            )
            if keep_going and not is_truncated:
                added_to_visited = edge.destination_account not in visited_accounts
                visited_accounts.add(edge.destination_account)
                explore(edge.destination_account)
                if added_to_visited:
                    visited_accounts.discard(edge.destination_account)
            used_transaction_ids.discard(edge.source_transaction_id)
            current_path.pop()

    explore(from_account)
    return PathSearchResult(paths=tuple(found), is_truncated=is_truncated)
