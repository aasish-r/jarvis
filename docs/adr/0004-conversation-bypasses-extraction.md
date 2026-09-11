# Conversation bypasses the extraction pipeline

A user turn in the Conversation is not persisted as an `input_sources` row and is not fanned through the AI Extraction Engine. The agent invokes Capabilities directly, because it has typed tools where the Journal and Telegram paths only had unstructured text. Extraction remains in place for Journal and Telegram until those surfaces retire. `input_sources` is a capture table shaped for one-shot text-to-actions, not for a Conversation, which carries roles, ordering, tool calls, view references, and streaming state.
