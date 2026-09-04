# Health quick-add automatic merge design

## Goal

Avoid duplicate health issues when a user logs a new wording for an existing issue. Quick add decides the relationship; users do not open a merge dialog or edit canonical metadata.

## Flow

1. An exact normalized-name or alias match continues to save directly to that existing issue without an LLM call.
2. For a new name, the backend asks the LLM to compare it only with the user's active issues in the same health domain. The result is one of `auto_merge`, `review`, or `separate` and may name one valid candidate issue.
3. `auto_merge` creates the entered issue and occurrence, then merges the new issue into the LLM-selected destination in the same transaction. The destination's display name and category remain unchanged. The existing merge record keeps the operation reversible.
4. `review` returns the candidate without writing an issue or occurrence. Quick add displays a compact inline notice: “Is this the same as {issue}?” The user chooses **Use existing issue** to save the occurrence against that issue, or **Save separately** to create the entered issue.
5. `separate`, an invalid LLM result, or an LLM failure creates the entered issue normally. A failed classifier never blocks logging and never triggers an automatic merge.

## UI

Quick add retains the existing exact-match shortcut. It replaces the manual merge workflow with the two-action review notice above. There is no dismiss action: this is part of an active save. Canonical name and category fields are removed from the merge dialog because quick-add merge decisions preserve the matched issue's metadata.

## Boundaries

- Same user and same domain only.
- The LLM selects only from server-provided active issue IDs; unrecognized IDs fall back to `separate`.
- Existing manual merge/reverse API records remain the audit and rollback mechanism for automatic merges.
- No database migration is needed.

## Verification

- Backend tests cover exact-match bypass, valid high-confidence auto-merge, review without writes, user choices, and invalid/failed classifier fallback.
- Frontend tests cover the review notice and its two save paths.
