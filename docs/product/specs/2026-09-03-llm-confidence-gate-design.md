# LLM Confidence Gate

## Intent

Save a clear LLM extraction directly and reserve the existing bell review flow for uncertain interpretations. The policy applies consistently to every LLM-generated suggestion, including Fitness capture, Journal extraction, Telegram input, goal nudges, and physical or mental health concerns.

The policy is about extracting user-stated facts, not diagnosing or inferring health conditions. Health records remain factual, patient-reported data.

## User flow

1. An extraction returns each item with `confidence` in `[0, 1]`, representing confidence that its type and structured fields correctly express the user's words.
2. The shared extraction-result boundary validates the item's structured data.
3. At `confidence >= 0.70`, it materializes the record through the existing domain handler and reports it as saved to the originating flow.
4. Below `0.70`, it creates the existing pending Suggestion and exposes it through the bell (and the existing source-specific review presentation).
5. If a payload fails structural validation, the shared boundary retries extraction once with the validation error and original user text. It only stages the repaired result when its confidence is below `0.70`; otherwise it saves it. An extraction that remains structurally invalid is preserved for operational retry, not sent to user review as an uneditable malformed draft.

The approved flow diagram is [2026-09-03-confidence-gate-mockup.html](../mockups/2026-09-03-confidence-gate-mockup.html).

## Architecture

- Add `confidence: float` to `ExtractedItem`; prompts require the LLM to provide it for every item. Parsed outputs outside `[0, 1]` are rejected by the schema.
- Add one `materialize_or_stage_extracted_item()` service at the Suggestions boundary. It owns the `0.70` decision, validates each known type, materializes directly when eligible, and otherwise calls the existing `create_suggestion()` path.
- Add one bounded repair attempt for invalid LLM structure. The retry reuses the original source text and tells the extractor exactly which schema fields failed. It does not loop, create a Suggestion, or ask the user to repair machine-invalid JSON.
- Move all LLM extraction consumers to that boundary: `fitness.capture_text`, `journal.trigger_extraction`, and `telegram.inbound.process_message`. Retire their duplicated direct-save/review branching.
- Bring health suggestion materialization into the same boundary using the existing occurrence creation service. It uses only extracted/user-reported fields and preserves the originating journal source and suggestion attribution.
- Task actions use the same `0.70` threshold for the complete extraction and target match; the shared boundary never applies an action without a resolved task owned by the user.
- Preserve existing data model ownership, input source linkage, idempotency, meal enrichment, and source-specific confirmation messages. No new UI, notification type, or external dependency is added.

## API and data

- Persist confidence with the pending suggestion so review/audit paths retain the decision context. Add a nullable `confidence` column to legacy rows; absence means not auto-eligible.
- Fitness capture returns both pending suggestions and directly materialized items so the frontend can refresh its existing data views without fabricating a bell entry.
- Existing suggestion list and bell response shapes remain backward compatible; confidence may be returned as optional metadata.

## Errors and safety

- The shared boundary validates user ownership and required fields before every write. Invalid LLM structure gets one targeted repair attempt; repeated invalid structure is logged for operational retry with the original input preserved. It is never saved.
- Health writes call the existing factual occurrence validation. They never generate a diagnosis, treatment, causal claim, or cross-profile write.
- A materialization failure does not roll back unrelated extracted items. It logs the failure and stages only that item for review.
- Existing Telegram duplicate-delivery protection remains the idempotency boundary.

## Acceptance criteria

1. `Weight is 92.6kg` with confidence `0.70` or higher saves a weight log and creates no bell item.
2. The same extraction below `0.70` creates a pending bell item and no weight log.
3. The rule is exercised for Fitness capture, Journal extraction, Telegram input, a health concern, and a task action.
4. A malformed high-confidence payload is repaired once from the original text; a successful repair follows the same `0.70` policy, and a second malformed result is not shown as a user-editable bell draft.
5. Legacy suggestions without confidence remain reviewable and retain their current behavior.
6. No path writes outside the authenticated user's data or bypasses health occurrence validation.

## Non-goals

- Confidence calibration, per-user threshold configuration, new notification channels, bell redesign, automatic medical diagnosis, or changing manually entered records.
