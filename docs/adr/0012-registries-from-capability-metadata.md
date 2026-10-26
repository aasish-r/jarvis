# Registries are derived from capability metadata

Every Capability now declares its own routing namespace, route tokens, and view spec on the `Capability` dataclass (all optional, deriving the namespace from the name when omitted), and the registry rejects duplicate names at construction. The routing vocabulary, view surface, and tool exposure are projected from that one declaration rather than maintained as parallel tables (`routing_keywords.py`, `views.py`) that drift out of sync, so adding a Capability keeps its namespace, synonyms, and renderable view in a single place.

## Amendment

View identity is owned by the single `VIEW_COMPONENTS` registry in `views.py` and rendered through `views.render()`, so Capability metadata is now only `namespace` + `route_tokens`; the import-time cross-check validates each spec's actions against the Capability registry. Backend↔web id parity is pinned by `backend/tests/test_view_component_ids.py`. The namespace vocabulary still lives in `routing_keywords.py` and is now projected **additively** onto each Capability's `route_tokens`, so a capability that declares its own tokens keeps them and gains its namespace's curated synonyms.

## Amendment (capability routing removed)

Capability routing was removed by [ADR-0041](0041-expose-full-capability-catalog.md):
`Capability.namespace`, `Capability.route_tokens`, `Capability.always_available` and
`CapabilityRegistry.in_namespace()` are deleted, and `routing_keywords.py` is gone with the router
that read it. The registry is still the single source for the model-facing tool list
(`CapabilityRegistry.tool_definitions()` returns every non-hidden Capability), and the duplicate-name
guard and the view-spec half of this ADR stand unchanged: view identity is owned by `VIEW_COMPONENTS`
in `views.py`, rendered through `views.render()`, and cross-checked against the registry at import
time.
