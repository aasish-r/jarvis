# The model is reached through one interface

Every caller that needs a language model crosses one seam: the `LLMClient` protocol (`complete`, `stream`, `stream_chat`) in `backend/app/ai/llm.py`, with `LiteLLMClient` as the production adapter and `get_llm_client()` as the settings-reading factory. We chose a structural protocol over a base class so tests can satisfy it with a fake and callers can depend on behaviour alone; the seam is where model swapping, retries, and auditing will concentrate.
