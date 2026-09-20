"""The domain import graph must stay acyclic across the P2-C1 cycle pairs.

The full graph still contains cycles owned by other work, so this asserts the
specific pairs P2-C1 broke: neither member may import the other.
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


def test_target_domain_pairs_are_acyclic():
    edges = _domain_edges()
    for left, right in CYCLE_PAIRS:
        assert not (right in edges.get(left, set()) and left in edges.get(right, set())), (
            f"{left} and {right} still import each other"
        )
