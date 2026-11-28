# Pending actions share one store, task writes one dispatcher

Both the Conversation and Telegram staged pending-action rows with their own copies of create/get/get_active/delete/consume, and task writes reached the domain through three paths (REST router, capability, Telegram callback) that each restated validation and date coercion. We replaced the duplicated pending lifecycle with one model-parameterized `PendingStore` in `app/core/pending.py` that each caller points at its own row model, and routed every task-write path through the single `apply_task_action` dispatcher in `domains/tasks/actions.py`, which now owns the update/start/reorder handlers and all payload coercion. The tables, persisted rows, and each service's public API are unchanged, and audit logging stays caller-controlled (`record_audit=False` for REST and capability writes, on for Telegram), so persisted and API behavior is preserved. Revisit only if a pending row needs a genuinely different expiry or consume contract, or a task write cannot be expressed as an action handler.

## Addendum (2026-11-28): consume records a resolution (#549)

`PendingStore.consume` now sets the row's `resolution` (`approved` / `rejected`) and returns it
only while it is open and unexpired, instead of deleting it; `get_active` ignores answered rows.
A caller that staged a row (a journal note) reads how it ended from the row. See ADR-0059's
review addendum.
