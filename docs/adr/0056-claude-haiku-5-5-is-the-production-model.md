# Claude Haiku 5.5 is the production model

## Context

Every LLM call in Jarvis goes through `LiteLLMClient` (`backend/app/ai/llm.py`, ADR-0010). Until now the
production model was DeepSeek, reached through LiteLLM. Moving to Anthropic's Claude Haiku 5.5 needs no new
seam, but the model has request rules the DeepSeek path never hit: any non-default `temperature` is an HTTP
400, and with no `max_tokens` LiteLLM sends a hard 4096 for an id missing from its cost map while Haiku 5.5
thinks by default and bills thinking tokens against that cap, so answers and tool-call JSON could truncate.

## Decision

- The default model is `anthropic/claude-haiku-5-5` (no date suffix), through the same LiteLLM seam. The key
  still comes from `LLM_API_KEY`.
- In `llm.py`, when the resolved provider is `anthropic`, `temperature` is dropped silently (callers still pass
  `temperature=0`) and every call path sends `max_tokens=ANTHROPIC_MAX_TOKENS` (16000). Other providers keep
  the old behaviour (temperature forwarded, no `max_tokens`), so switching `LLM_MODEL` back still works.
- Thinking stays on at the model's default effort; no `reasoning_effort`/`thinking` params are sent. Thinking
  text arrives as `reasoning_content`/`thinking_blocks`, which the app never reads, so it cannot leak into answers.
- The Assistant tool loop does not replay thinking blocks with assistant tool-call messages. Anthropic accepts
  history without them, and ADR-0043's client-executed tool discovery changes the `tools` array mid-turn, which
  would invalidate every replayed block.
- `DEFAULT_TIMEOUT_SECONDS` rises from 30 to 60 for thinking-on responses.

## Consequences

- `LLM_API_KEY` must be an Anthropic Console API key. The prod `LLM_MODEL` and `LLM_PLANNING_MODEL` secrets
  must be updated; old DeepSeek values keep working only with a DeepSeek key.
- The model can refuse; refusals surface as ordinary (possibly empty) replies.
- LiteLLM's cost map has no price for this id, so cost telemetry is unpriced; token counts are still recorded.
- Prompt-cache behaviour measured on DeepSeek (ADR-0043 addendum) does not carry over and is unmeasured here.

## Status

Accepted (2026-11-19).
