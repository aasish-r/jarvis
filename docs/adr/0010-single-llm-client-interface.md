# The model is reached through one interface

Every caller that needs a language model crosses one seam: the `LLMClient` protocol (`complete`, `stream`, `stream_chat`) in `backend/app/ai/llm.py`, with `LiteLLMClient` as the production adapter and `get_llm_client()` as the settings-reading factory. We chose a structural protocol over a base class so tests can satisfy it with a fake and callers can depend on behaviour alone; the seam is where model swapping, retries, and auditing will concentrate.

## Amendment: nested model calls go through `CapabilityContext.llm(alias)`

A Capability that needs its own model reasoning (planning, meal extraction) no longer constructs a `LiteLLMClient` mid-run. The trust spine injects `get_llm_client` into `CapabilityContext.llm_factory` in one place, and the Capability asks `context.llm(alias)` for a client — `alias` selects a settings model alias, `None` means the default. A directly built context falls back to the same factory lazily. The protocol and `get_llm_client` are unchanged; the context method is only the injection point.
