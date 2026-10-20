# Effects are declared at one typed seam

Every write declares the resources it dirtied through one typed seam: `EffectResource` enumerates the 18 resource tokens, `write_effect(resource, identity)` is the preferred service-layer caller, and `emit_effect` keeps accepting raw strings at runtime until the Phase 1 sweep migrates the remaining call sites. We froze the token list as a `StrEnum` because bare strings were unverifiable — a typo like `dayplan` silently produced an effect the client could never map, and the closed set of resources could only be discovered by grepping, so the wire format (`resource:identity`) is deliberately unchanged to leave the client contract alone. Revisit only if resources stop being a closed set (for example, user-defined namespaces) or every write route collapses to a single resource.

## Amendment (2026-09-20)

The Phase 1 sweep found four write paths that declared no effect at all — the `comments`, `events`, `profiles` and `sleep` domains. The closed set grows to 22 tokens with those resources added, so the missing writes can declare staleness through the same seam instead of staying invisible to the client cache. No wire-format change.

## Amendment (2026-10-20)

The coaching signal framework (#173) introduces the `coaching` domain and its signal-state writes. The closed set grows to 23 tokens with `coaching` added, so the deterministic opener path can declare that the coach's state changed through the same seam. This issue wires no surface yet; the token exists for the writes that #176/#177/#179 build on. No wire-format change.
