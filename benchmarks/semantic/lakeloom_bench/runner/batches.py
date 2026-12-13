"""Split a scan into proposal batches that can each be approved (ADR 0019, finding 1).

Two limits meet on large scans:

- OpenMetadata accepts at most 1000 operations in one native change set, so a large scan
  cannot be one proposal part;
- a multi-part proposal whose relations point at a concept proposed in a *later* part
  cannot be approved (finding 1).

So the runner proposes in batches of tables, each approved before the next. It orders
the tables by foreign-key dependency: the strongly connected components (tables in a
foreign-key cycle stay together), in topological order with targets first. Consecutive
components are then packed into batches under an operation budget. Every relation then
points inside its own batch or at a concept that is already approved. The resulting model
is the same as one big proposal; only the review is split.

The operation estimate per table is ``1 + columns + foreign keys + 1`` (concept, attributes,
relations, a margin for axioms). A single component over the budget is still one batch;
OpenMetadata will refuse it, and the run will say so.
"""

from collections.abc import Mapping, Sequence
from typing import Any

__all__ = ["estimate_ops", "plan_batches", "scan_graph"]


def scan_graph(tables: Sequence[Mapping[str, Any]]) -> tuple[dict[str, set[str]], dict[str, int]]:
    """From a scan record's tables: table → FK target tables (in the scan), and op estimates."""
    names = {str(t["ref"]["name"]) for t in tables}
    targets: dict[str, set[str]] = {}
    ops: dict[str, int] = {}
    for table in tables:
        name = str(table["ref"]["name"])
        description: Mapping[str, Any] = table.get("description") or {}
        constraints: Sequence[Mapping[str, Any]] = description.get("constraints") or []
        refs = {
            str((c.get("ref_table") or {}).get("name"))
            for c in constraints
            if c.get("kind") == "foreign_key" and c.get("ref_table")
        }
        targets[name] = refs & names
        ops[name] = estimate_ops(len(description.get("columns") or []), len(constraints))
    return targets, ops


def estimate_ops(columns: int, constraints: int) -> int:
    return 1 + columns + constraints + 1


def _components(graph: Mapping[str, set[str]]) -> list[list[str]]:
    """Tarjan's SCCs, emitted with dependencies (FK targets) first."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    result: list[list[str]] = []
    counter = 0

    def visit(node: str) -> None:
        nonlocal counter
        index[node] = low[node] = counter
        counter += 1
        stack.append(node)
        on_stack.add(node)
        for nxt in sorted(graph.get(node, set())):
            if nxt not in index:
                visit(nxt)
                low[node] = min(low[node], low[nxt])
            elif nxt in on_stack:
                low[node] = min(low[node], index[nxt])
        if low[node] == index[node]:
            component: list[str] = []
            while True:
                top = stack.pop()
                on_stack.discard(top)
                component.append(top)
                if top == node:
                    break
            result.append(sorted(component))

    for node in sorted(graph):
        if node not in index:
            visit(node)
    return result  # Tarjan emits a component after all components it points to


def plan_batches(
    graph: Mapping[str, set[str]], ops: Mapping[str, int], budget: int
) -> list[list[str]]:
    batches: list[list[str]] = []
    current: list[str] = []
    size = 0
    for component in _components(graph):
        cost = sum(ops.get(t, 1) for t in component)
        if current and size + cost > budget:
            batches.append(current)
            current, size = [], 0
        current.extend(component)
        size += cost
    if current:
        batches.append(current)
    return batches
