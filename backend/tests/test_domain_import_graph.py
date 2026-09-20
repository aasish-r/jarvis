"""The domain import graph must not regress toward the cycles P2-C1 broke.

P2-C1 removed the direct back-edges for four pairs; a pair being "acyclic" here
means **neither member imports the other directly** (the original shape was a
mutual import). It does not mean the whole graph is acyclic: those pairs still
sit inside one larger transitive cycle, and full-graph acyclicity is not yet
achievable. So the second test pins the remaining strongly connected components
to the documented set — a *new* cycle (or a newly broken one) fails and must be
reviewed deliberately.
"""

import ast
from pathlib import Path

import app.domains

DOMAINS_ROOT = Path(app.domains.__file__).resolve().parent

CYCLE_PAIRS = (
    ("tasks", "planner"),
    ("fitness", "suggestions"),
    ("mental", "wellbeing"),
    ("health", "suggestions"),
)

# The one remaining cycle group. It is a single transitive blob rather than the
# four original pairs because the pairs were only broken at the direct-edge
# level; every member reaches every other through the services they share. When
# a later pass dissolves it, update this constant on purpose.
KNOWN_CYCLE_GROUPS = (
    frozenset(
        {
            "comments",
            "fitness",
            "goals",
            "health",
            "health_connect",
            "journal",
            "mental",
            "notifications",
            "planner",
            "settings",
            "suggestions",
            "tasks",
            "telegram",
        }
    ),
)


def _domain(module: str) -> str | None:
    if not module.startswith("app.domains."):
        return None
    parts = module.split(".")
    return parts[2] if len(parts) > 2 else None


def _imports(tree: ast.AST) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                found.add(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
    return found


def _domain_edges() -> dict[str, set[str]]:
    edges: dict[str, set[str]] = {}
    for path in DOMAINS_ROOT.rglob("*.py"):
        source = path.relative_to(DOMAINS_ROOT).parts[0]
        edges.setdefault(source, set())
        for imported in _imports(ast.parse(path.read_text())):
            target = _domain(imported)
            if target is not None and target != source:
                edges[source].add(target)
    return edges


def _strongly_connected_components(edges: dict[str, set[str]]) -> list[set[str]]:
    """Tarjan's algorithm, iterative enough for ~32 domains (recursion is fine)."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    counter = 0
    components: list[set[str]] = []

    def visit(node: str) -> None:
        nonlocal counter
        index[node] = low[node] = counter
        counter += 1
        stack.append(node)
        on_stack.add(node)
        for neighbour in edges.get(node, set()):
            if neighbour not in index:
                visit(neighbour)
                low[node] = min(low[node], low[neighbour])
            elif neighbour in on_stack:
                low[node] = min(low[node], index[neighbour])
        if low[node] == index[node]:
            component: set[str] = set()
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.add(member)
                if member == node:
                    break
            components.append(component)

    for node in sorted(edges):
        if node not in index:
            visit(node)
    return components


def test_target_domain_pairs_are_acyclic():
    edges = _domain_edges()
    for left, right in CYCLE_PAIRS:
        assert not (right in edges.get(left, set()) and left in edges.get(right, set())), (
            f"{left} and {right} still import each other"
        )


def test_remaining_cycles_match_the_documented_set():
    components = _strongly_connected_components(_domain_edges())
    actual = {frozenset(component) for component in components if len(component) > 1}
    assert actual == set(KNOWN_CYCLE_GROUPS), (
        "domain import cycles changed; a new cycle must be broken or the known "
        f"set updated deliberately. new={sorted(map(sorted, actual - set(KNOWN_CYCLE_GROUPS)))} "
        f"gone={sorted(map(sorted, set(KNOWN_CYCLE_GROUPS) - actual))}"
    )
