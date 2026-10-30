"""The View Component contract must line up across the backend and the web.

The wire id in a ``ViewReference`` is forwarded verbatim by ``ViewPanel`` to
``ViewComponentHost``; an id the web registry does not know renders "This view
isn't available yet." These tests read the declarations from source, so a rename
on one side fails here instead of silently blanking a Pane in production.

The web declaration is a **subset** of the backend one: a device (Android) may
invoke an action the web does not register, but every web registration id,
title, form, fill flag and action (id -> Capability name) must be one the
backend spec also declares, because ``/api/conversation/actions/invoke``
resolves the action against ``views.py``. A web action the backend does not
allow is a runtime 404; a mismatched Capability is a 409.

Parsing source is deliberate. The frontend registry cannot be imported from
pytest, and importing the backend registry would only prove the backend agrees
with itself — the drift this guards against is a literal in one tree that the
other tree never learned about.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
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
    "finance.overview": "Money workspace view lands with #327 (T2)",
    "finance.trends": "Spending trends view lands with #328 (T3)",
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
_FORM_FIELD = re.compile(r'^\s*form: "(?P<form>[^"]+)",$', re.M)
_FILL_FIELD = re.compile(r"^\s*fill: (?P<fill>true|false),$", re.M)
_COMPONENT_FIELD = re.compile(r"^\s*component: (?P<name>[A-Za-z_][A-Za-z0-9_]*),$", re.M)
_ACTIONS_FIELD = re.compile(r"^\s*actions: \{", re.M)
_OBJECT_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CAPABILITY_FIELD = re.compile(r'capability: "(?P<capability>[^"]+)"')
_TS_OBJECT_CONSTANT = re.compile(r"^(?:export )?const (?P<name>[A-Za-z_][A-Za-z0-9_]*) = \{", re.M)


@dataclass(frozen=True)
class BackendViewSpec:
    """The backend-declared contract for one View Component, read from source."""

    title: str
    form: str
    fill: bool
    actions: dict[str, str]


@dataclass(frozen=True)
class WebViewRegistration:
    """The web-declared contract for one View Component, read from source."""

    title: str
    form: str
    fill: bool
    component: str
    actions: dict[str, str]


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


def _module_object_constants(tree: ast.Module) -> dict[str, ast.Dict]:
    """Module-level dict constants, used to resolve `**_BULK_TASK_ACTIONS` spreads."""
    objects: dict[str, ast.Dict] = {}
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
        if target is not None and isinstance(value, ast.Dict):
            objects[target] = value
    return objects


def _action_map_from_ast(objects: dict[str, ast.Dict], node: ast.expr) -> dict[str, str]:
    """Resolve a backend `actions={...}` literal to action id -> Capability name."""
    assert isinstance(node, ast.Dict), (
        f"View Component actions at {VIEWS_SOURCE}:{node.lineno} must be an object literal"
    )
    capabilities: dict[str, str] = {}
    for key, value in zip(node.keys, node.values, strict=True):
        if key is None:
            assert isinstance(value, ast.Name) and value.id in objects, (
                f"`**{ast.unparse(value)}` at {VIEWS_SOURCE}:{value.lineno} must name a "
                "module-level View Component action map"
            )
            capabilities.update(_action_map_from_ast(objects, objects[value.id]))
            continue
        action_id = _string_constant(key)
        assert action_id is not None, (
            f"View Component action id at {VIEWS_SOURCE}:{key.lineno} must be a literal"
        )
        assert isinstance(value, ast.Call) and _is_named(value.func, "ViewComponentAction"), (
            f"View Component action {action_id!r} at {VIEWS_SOURCE}:{value.lineno} must be a "
            "ViewComponentAction(...) call"
        )
        capability = _string_constant(
            _keyword(value, "capability") or (value.args[0] if value.args else None)
        )
        assert capability is not None, (
            f"View Component action {action_id!r} at {VIEWS_SOURCE}:{value.lineno} needs a "
            "literal Capability name"
        )
        capabilities[action_id] = capability
    return capabilities


def _backend_specs() -> dict[str, BackendViewSpec]:
    """Every `ViewComponentSpec(id=...)` in ``views.py``: id -> declared contract."""
    tree = ast.parse(VIEWS_SOURCE.read_text())
    objects = _module_object_constants(tree)
    specs: dict[str, BackendViewSpec] = {}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and _is_named(node.func, "ViewComponentSpec")):
            continue
        component_id = _string_constant(
            _keyword(node, "id") or (node.args[0] if node.args else None)
        )
        assert component_id is not None, (
            f"ViewComponentSpec at {VIEWS_SOURCE}:{node.lineno} needs a literal id"
        )
        title = _string_constant(_keyword(node, "title"))
        form = _string_constant(_keyword(node, "form"))
        assert title is not None and form is not None, (
            f"ViewComponentSpec {component_id!r} at {VIEWS_SOURCE}:{node.lineno} needs a "
            "literal title and form"
        )
        fill_node = _keyword(node, "fill")
        fill = False
        if fill_node is not None:
            assert isinstance(fill_node, ast.Constant) and isinstance(fill_node.value, bool), (
                f"ViewComponentSpec {component_id!r} fill at {VIEWS_SOURCE}:{fill_node.lineno} "
                "must be a literal bool"
            )
            fill = fill_node.value
        actions_node = _keyword(node, "actions")
        actions = {} if actions_node is None else _action_map_from_ast(objects, actions_node)
        assert component_id not in specs, f"duplicate backend View Component spec {component_id!r}"
        specs[component_id] = BackendViewSpec(title=title, form=form, fill=fill, actions=actions)
    assert specs, f"no ViewComponentSpec(...) found in {VIEWS_SOURCE}"
    return specs


def _backend_spec_ids() -> list[str]:
    """Every literal `ViewComponentSpec(id=...)` in ``views.py``."""
    return list(_backend_specs())


def _object_body(source: str, open_brace: int) -> tuple[str, int]:
    """Brace-match the object literal starting at `open_brace`.

    Returns the text between the braces and the index just past the closing
    brace. String-aware, so braces inside a title/label never unbalance it.
    """
    depth = 0
    in_string = False
    cursor = open_brace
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
                return source[open_brace + 1 : cursor], cursor + 1
        cursor += 1
    raise AssertionError(f"unbalanced braces in {WEB_INDEX} at offset {open_brace}")


def _registration_bodies(source: str) -> list[str]:
    """The object literal of each `registerViewComponent({...})` call.

    Brace matching rather than a non-greedy regex, so nested `actions` objects
    stay inside the same registration.
    """
    bodies: list[str] = []
    search_from = 0
    while (match := _REGISTRATION_START.search(source, search_from)) is not None:
        body, search_from = _object_body(source, match.end() - 1)  # match ends on `{`
        bodies.append(body)
    return bodies


def _ts_object_entries(body: str) -> tuple[dict[str, str], list[str]]:
    """Top-level `action: { capability: "..." }` entries and `...CONST` spreads.

    ``body`` is a TS object literal: a registration's `actions` map, or a shared
    action map spread into registrations. Action values are object literals so a
    label may wrap lines; only the capability is compared across trees.
    """
    entries: dict[str, str] = {}
    spreads: list[str] = []
    cursor = 0
    while True:
        while cursor < len(body) and body[cursor] in " \t\r\n,":
            cursor += 1
        if cursor >= len(body):
            return entries, spreads
        if body.startswith("...", cursor):
            name = _OBJECT_KEY.match(body, cursor + 3)
            assert name is not None, (
                f"unparsable action-map spread at {WEB_INDEX}: {body[cursor : cursor + 80]!r}"
            )
            spreads.append(name.group())
            cursor = name.end()
            continue
        name = _OBJECT_KEY.match(body, cursor)
        assert name is not None, (
            f"unparsable action-map entry at {WEB_INDEX}: {body[cursor : cursor + 80]!r}"
        )
        action_id = name.group()
        cursor = name.end()
        while cursor < len(body) and body[cursor] in " \t\r\n":
            cursor += 1
        assert cursor < len(body) and body[cursor] == ":", (
            f"view action {action_id!r} has no `:` in {WEB_INDEX}"
        )
        cursor += 1
        while cursor < len(body) and body[cursor] in " \t\r\n":
            cursor += 1
        assert cursor < len(body) and body[cursor] == "{", (
            f"view action {action_id!r} must be an object literal in {WEB_INDEX}"
        )
        action_body, cursor = _object_body(body, cursor)
        capability = _CAPABILITY_FIELD.search(action_body)
        assert capability is not None, (
            f'view action {action_id!r} is missing a literal `capability: "..."` in {WEB_INDEX}'
        )
        assert action_id not in entries, f"duplicate view action {action_id!r} in {WEB_INDEX}"
        entries[action_id] = capability.group("capability")


def _ts_shared_action_maps(source: str) -> dict[str, dict[str, str]]:
    """Module-level action maps that registrations spread in (TASK_BULK_ACTIONS)."""
    maps: dict[str, dict[str, str]] = {}
    for match in _TS_OBJECT_CONSTANT.finditer(source):
        body, _ = _object_body(source, match.end() - 1)  # match ends on `{`
        entries, spreads = _ts_object_entries(body)
        assert not spreads, (
            f"shared action map {match.group('name')!r} spreads another map in {WEB_INDEX}"
        )
        maps[match.group("name")] = entries
    return maps


def _web_registrations() -> dict[str, WebViewRegistration]:
    """Every registration in ``index.ts``: id -> its declared contract."""
    source = WEB_INDEX.read_text()
    constants = dict(_TS_STRING_CONSTANT.findall(source))
    shared_actions = _ts_shared_action_maps(source)
    registrations: dict[str, WebViewRegistration] = {}
    for body in _registration_bodies(source):
        id_match = _ID_FIELD.search(body)
        title_match = _TITLE_FIELD.search(body)
        form_match = _FORM_FIELD.search(body)
        component_match = _COMPONENT_FIELD.search(body)
        assert id_match is not None, f"registration without an `id:` line in {WEB_INDEX}:\n{body}"
        assert title_match is not None, (
            f"registration without a `title:` line in {WEB_INDEX}:\n{body}"
        )
        assert form_match is not None, (
            f"registration without a `form:` line in {WEB_INDEX}:\n{body}"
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
        actions: dict[str, str] = {}
        actions_match = _ACTIONS_FIELD.search(body)
        if actions_match is not None:
            actions_body, _ = _object_body(body, actions_match.end() - 1)
            actions, spreads = _ts_object_entries(actions_body)
            for spread in spreads:
                assert spread in shared_actions, (
                    f"unresolved action-map spread {spread!r} in {WEB_INDEX}"
                )
                duplicates = sorted(set(actions) & set(shared_actions[spread]))
                assert not duplicates, (
                    f"view action(s) {duplicates} declared both inline and via `...{spread}` "
                    f"in {WEB_INDEX}"
                )
                actions.update(shared_actions[spread])
        fill_match = _FILL_FIELD.search(body)
        fill = fill_match is not None and fill_match.group("fill") == "true"
        assert component_id not in registrations, f"duplicate web registration {component_id!r}"
        registrations[component_id] = WebViewRegistration(
            title=title_match.group("title"),
            form=form_match.group("form"),
            fill=fill,
            component=component_match.group("name"),
            actions=actions,
        )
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


def test_every_web_registration_is_a_backend_spec_or_the_documented_alias():
    """Containment is one-way: the web may not invent a View Component."""
    web_ids = set(_web_registrations())
    spec_ids = set(_backend_spec_ids())
    unknown = sorted(web_ids - spec_ids - set(LEGACY_WEB_ALIASES))
    assert not unknown, (
        f"web View Component registrations with no backend spec: {unknown}. "
        f"Declare them in {VIEWS_SOURCE.relative_to(REPO_ROOT)} or delete them from "
        f"{WEB_INDEX.relative_to(REPO_ROOT)}."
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
            f"legacy alias {alias!r} must map to the same component and contract as {canonical!r}"
        )


def test_web_registration_title_form_and_fill_match_the_backend_spec():
    """The wire title renders, and the host dispatches on form + fill; pin both."""
    registrations = _web_registrations()
    specs = _backend_specs()
    mismatches: list[str] = []
    for component_id, registration in sorted(registrations.items()):
        if component_id in LEGACY_WEB_ALIASES:
            # Pinned to its canonical registration by the test above.
            continue
        spec = specs[component_id]  # guarded by the id-containment test
        for field in ("title", "form", "fill"):
            web_value = getattr(registration, field)
            backend_value = getattr(spec, field)
            if web_value != backend_value:
                mismatches.append(
                    f"{component_id}: {field} web={web_value!r} backend={backend_value!r}"
                )
    assert not mismatches, (
        "web View Component declarations drifted from the backend specs "
        f"({WEB_INDEX.relative_to(REPO_ROOT)} vs {VIEWS_SOURCE.relative_to(REPO_ROOT)}):\n  "
        + "\n  ".join(mismatches)
    )


def test_every_web_action_is_allowlisted_by_the_backend_for_that_component():
    """Every web action must exist on the backend spec and name its Capability.

    Backend-only actions (registered for Android through the same allowlist) are
    allowed, so this checks containment, not equality. An action the backend does
    not list is a 404 from `/actions/invoke`; a different Capability name is a 409.
    """
    registrations = _web_registrations()
    specs = _backend_specs()
    problems: list[str] = []
    for component_id, registration in sorted(registrations.items()):
        if component_id in LEGACY_WEB_ALIASES:
            continue
        spec = specs[component_id]  # guarded by the id-containment test
        for action_id, capability in sorted(registration.actions.items()):
            backend_capability = spec.actions.get(action_id)
            if backend_capability is None:
                problems.append(
                    f"{component_id}: action {action_id!r} names capability {capability!r} "
                    f"but is not in the backend allowlist (backend has {sorted(spec.actions)})"
                )
            elif backend_capability != capability:
                problems.append(
                    f"{component_id}: action {action_id!r} capability "
                    f"web={capability!r} backend={backend_capability!r}"
                )
    assert not problems, (
        "web View Component actions drifted from the backend allowlist "
        f"({WEB_INDEX.relative_to(REPO_ROOT)} vs {VIEWS_SOURCE.relative_to(REPO_ROOT)}):\n  "
        + "\n  ".join(problems)
    )
