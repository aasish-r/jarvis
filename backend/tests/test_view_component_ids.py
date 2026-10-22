"""The View Component ids must line up across the backend and the web.

The wire id in a ``ViewReference`` is forwarded verbatim by ``ViewPanel`` to
``ViewComponentHost``; an id the web registry does not know renders "This view
isn't available yet." These tests read the declarations from source, so a rename
on one side fails here instead of silently blanking a Pane in production.

Parsing source is deliberate. The frontend registry cannot be imported from
pytest, and importing the backend registry would only prove the backend agrees
with itself — the drift this guards against is a literal in one tree that the
other tree never learned about.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CAPABILITIES_DIR = REPO_ROOT / "backend/app/ai/capabilities"
VIEWS_SOURCE = CAPABILITIES_DIR / "views.py"
WEB_INDEX = REPO_ROOT / "frontend/src/viewComponents/index.ts"

# Backend specs that are intentionally unbuilt on the web. They are still
# emitted by a capability, so building the Pane means deleting its entry here —
# the test below fails if a pending id gains a web registration.
PENDING_WEB_COMPONENTS = {
    "sleep.summary": "the sleep summary Pane is not implemented on the web yet",
    "mental.mood": "the mood Pane is not implemented on the web yet",
}

# The one non-dotted web id: `coaching_plan_vs_actual` was renamed to
# `coaching.planVsActual`, and persisted `messages.view_references` may still
# carry the old id. `index.ts` registers the alias with the same component.
LEGACY_WEB_ALIASES = {"coaching_plan_vs_actual": "coaching.planVsActual"}

# `views.py`'s `render()` resolves the spec id and its generic `view.show`
# runner forwards the resulting reference; every other emission must be a
# literal or a module-level string constant.
DYNAMIC_EMISSION_ALLOWLIST = {("views.py", "spec.id"), ("views.py", "view.component_id")}

_DOTTED_ID = re.compile(r"^[a-z][a-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")
_TS_STRING_CONSTANT = re.compile(r'^(?:export )?const ([A-Za-z_][A-Za-z0-9_]*) = "([^"]+)";$', re.M)
_REGISTRATION_START = re.compile(r"registerViewComponent<[^>]*>\(\{")
_ID_FIELD = re.compile(r'^\s*id: (?:"(?P<literal>[^"]+)"|(?P<name>[A-Za-z_][A-Za-z0-9_]*)),$', re.M)
_TITLE_FIELD = re.compile(r'^\s*title: "(?P<title>[^"]+)",$', re.M)
_COMPONENT_FIELD = re.compile(r"^\s*component: (?P<name>[A-Za-z_][A-Za-z0-9_]*),$", re.M)


def _keyword(call: ast.Call, name: str) -> ast.expr | None:
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


def _is_named(node: ast.expr, name: str) -> bool:
    return isinstance(node, ast.Name) and node.id == name


def _string_constant(node: ast.expr | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _module_string_constants(tree: ast.Module) -> dict[str, str]:
    constants: dict[str, str] = {}
    for node in tree.body:
        target: str | None = None
        value: ast.expr | None = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            if isinstance(node.targets[0], ast.Name):
                target = node.targets[0].id
                value = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target = node.target.id
            value = node.value
        if target is not None:
            resolved = _string_constant(value)
            if resolved is not None:
                constants[target] = resolved
    return constants


def _backend_spec_ids() -> list[str]:
    """Every literal `ViewComponentSpec(id=...)` in ``views.py``."""
    tree = ast.parse(VIEWS_SOURCE.read_text())
    ids: list[str] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and _is_named(node.func, "ViewComponentSpec")):
            continue
        value = _keyword(node, "id") or (node.args[0] if node.args else None)
        resolved = _string_constant(value)
        assert resolved is not None, (
            f"ViewComponentSpec at {VIEWS_SOURCE}:{node.lineno} needs a literal id"
        )
        ids.append(resolved)
    assert ids, f"no ViewComponentSpec(id=...) found in {VIEWS_SOURCE}"
    return ids


def _registration_bodies(source: str) -> list[str]:
    """The object literal of each `registerViewComponent({...})` call.

    Brace matching rather than a non-greedy regex, so nested `actions` objects
    stay inside the same registration.
    """
    bodies: list[str] = []
    search_from = 0
    while (match := _REGISTRATION_START.search(source, search_from)) is not None:
        start = match.end() - 1  # the opening brace
        depth = 0
        in_string = False
        cursor = start
        while cursor < len(source):
            char = source[cursor]
            if in_string:
                if char == "\\":
                    cursor += 2
                    continue
                if char == '"':
                    in_string = False
            elif char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    bodies.append(source[start + 1 : cursor])
                    search_from = cursor + 1
                    break
            cursor += 1
        else:
            raise AssertionError(f"unbalanced braces in a registration at {WEB_INDEX}")
    return bodies


def _web_registrations() -> dict[str, dict[str, str]]:
    """Every registration in ``index.ts``: id -> {title, component}."""
    source = WEB_INDEX.read_text()
    constants = {name: value for name, value in _TS_STRING_CONSTANT.findall(source)}
    registrations: dict[str, dict[str, str]] = {}
    for body in _registration_bodies(source):
        id_match = _ID_FIELD.search(body)
        title_match = _TITLE_FIELD.search(body)
        component_match = _COMPONENT_FIELD.search(body)
        assert id_match is not None, f"registration without an `id:` line in {WEB_INDEX}:\n{body}"
        assert title_match is not None, (
            f"registration without a `title:` line in {WEB_INDEX}:\n{body}"
        )
        assert component_match is not None, (
            f"registration without a `component:` line in {WEB_INDEX}:\n{body}"
        )
        if id_match.group("literal") is not None:
            component_id = id_match.group("literal")
        else:
            name = id_match.group("name")
            assert name in constants, f"unresolved registration id constant {name!r} in {WEB_INDEX}"
            component_id = constants[name]
        assert component_id not in registrations, f"duplicate web registration {component_id!r}"
        registrations[component_id] = {
            "title": title_match.group("title"),
            "component": component_match.group("name"),
        }
    assert registrations, f"no registerViewComponent calls found in {WEB_INDEX}"
    return registrations


def _emitted_component_ids() -> dict[str, list[str]]:
    """Every resolvable `component_id=` emitted by a capability, with locations."""
    emitted: dict[str, list[str]] = {}
    dynamic: set[tuple[str, str]] = set()
    for path in sorted(CAPABILITIES_DIR.glob("*.py")):
        tree = ast.parse(path.read_text())
        constants = _module_string_constants(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            value = _keyword(node, "component_id")
            if value is None:
                continue
            resolved = _string_constant(value)
            if resolved is None and isinstance(value, ast.Name):
                resolved = constants.get(value.id)
            if resolved is None:
                dynamic.add((path.name, ast.unparse(value)))
                continue
            emitted.setdefault(resolved, []).append(f"{path.name}:{value.lineno}")
    unexpected = sorted(dynamic - DYNAMIC_EMISSION_ALLOWLIST)
    assert not unexpected, (
        f"capabilities emit component ids from expressions this test cannot resolve: {unexpected}"
    )
    assert emitted, f"no component_id= emissions found under {CAPABILITIES_DIR}"
    return emitted


def test_every_backend_spec_is_registered_on_the_web_or_pending():
    web_ids = set(_web_registrations())
    spec_ids = set(_backend_spec_ids())
    missing = sorted(spec_ids - web_ids - set(PENDING_WEB_COMPONENTS))
    assert not missing, (
        f"backend View Component specs with no web registration: {missing}. "
        f"Register them in {WEB_INDEX.relative_to(REPO_ROOT)} or add them to "
        "PENDING_WEB_COMPONENTS with a reason."
    )


def test_pending_components_are_real_specs_and_still_unbuilt():
    web_ids = set(_web_registrations())
    spec_ids = set(_backend_spec_ids())
    unknown = sorted(set(PENDING_WEB_COMPONENTS) - spec_ids)
    assert not unknown, f"PENDING_WEB_COMPONENTS names ids that are not backend specs: {unknown}"
    built = sorted(set(PENDING_WEB_COMPONENTS) & web_ids)
    assert not built, (
        f"pending View Components now have web registrations: {built}; remove them from PENDING_WEB_COMPONENTS"
    )


def test_every_capability_emission_exists_in_the_backend_specs():
    emitted = _emitted_component_ids()
    spec_ids = set(_backend_spec_ids())
    unknown = sorted(set(emitted) - spec_ids)
    assert not unknown, f"capabilities emit unknown View Component ids: {unknown} (see {emitted})"


def test_web_registration_ids_are_dotted_or_the_documented_alias():
    web_ids = set(_web_registrations())
    non_dotted = {component_id for component_id in web_ids if not _DOTTED_ID.match(component_id)}
    assert non_dotted == set(LEGACY_WEB_ALIASES), (
        "web View Component ids must be namespaced `namespace.component`; the only "
        f"exception is the documented legacy alias {sorted(LEGACY_WEB_ALIASES)}. "
        f"Offending ids: {sorted(non_dotted)}."
    )
    for canonical in LEGACY_WEB_ALIASES.values():
        assert canonical in web_ids, f"legacy alias {canonical!r} canonical id is not registered"


def test_the_legacy_alias_renders_the_same_component_as_its_canonical_id():
    registrations = _web_registrations()
    for alias, canonical in LEGACY_WEB_ALIASES.items():
        assert alias in registrations and canonical in registrations
        assert registrations[alias] == registrations[canonical], (
            f"legacy alias {alias!r} must map to the same component and title as {canonical!r}"
        )
