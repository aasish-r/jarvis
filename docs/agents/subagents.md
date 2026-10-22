# Subagents

Subagents inherit the session model unless an explicit `model` is passed. Verify a model id is available in your harness before dispatching — a stale id fails the dispatch. Model ids are harness-specific, so treat the id below as a dated example, not a supported list.

On the opencode harness, the known-good cheap default is `opencode-go/deepseek-v4.1-flash`. `amazon-bedrock/deepseek-chat` and `deepseek/deepseek-chat` are unavailable there and fail the dispatch.
