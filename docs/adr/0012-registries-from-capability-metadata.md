# Registries are derived from capability metadata

Every Capability now declares its own routing namespace, route tokens, and view spec on the `Capability` dataclass (all optional, deriving the namespace from the name when omitted), and the registry rejects duplicate names at construction. The routing vocabulary, view surface, and tool exposure are projected from that one declaration rather than maintained as parallel tables (`routing_keywords.py`, `views.py`) that drift out of sync, so adding a Capability keeps its namespace, synonyms, and renderable view in a single place.
