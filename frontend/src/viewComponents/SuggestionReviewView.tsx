import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiErrorOf } from "../api/errors";
import { updateSuggestionFields } from "../api/suggestions";
import { SuggestionDetails, TaskProvenance } from "../components/BellCard";
import { HealthSuggestionCard } from "../components/HealthSuggestionCard";
import { RepeatEditor } from "../components/RepeatEditor";
import { useSuggestions } from "../hooks/useSuggestions";
import { useSuggestionReviewActions } from "../hooks/useSuggestionReviewActions";
import {
  COACHING_OFFER,
  coachingApproveLabel,
  coachingDismissLabel,
  suggestionProvenance,
  suggestionTypeLabel,
} from "../lib/coachingBell";
import { todayLocalIso } from "../lib/dates";
import { queryKeys } from "../lib/queryKeys";
import {
  defaultRecurrence,
  recurrenceEquals,
  repeatDisplayLabel,
  taskRepeatPayload,
} from "../lib/recurrence";
import {
  repeatRuleFromParsedData,
  suggestionRepeatLabel,
} from "../lib/suggestions";
import type { Suggestion, SuggestionFieldsPatch } from "../types/api";
import type { EffortCategory } from "../types/planner";
import type { RecurrenceInput } from "../types/recurrence";
import {
  Button,
  Field,
  Input,
  SectionLabel,
  Select,
  Text,
  Textarea,
} from "../ui";
import type { ViewComponentProps } from "./registry";

/** The suggestion types the health card owns; the Pane renders that card as-is. */
const HEALTH_SUGGESTION_TYPES = new Set([
  "physical_health_issue",
  "mental_health_issue",
]);

const PRIORITIES = [1, 2, 3, 4, 5] as const;
const EFFORT_LEVELS = ["light", "medium", "heavy"] as const;
// The shared task-field vocabulary, typed against the canonical planner union so
// the Pane and the task UI cannot silently drift. QuickAddModal keeps its own
// copy for now (out of scope for this change).
const EFFORT_CATEGORIES: readonly EffortCategory[] = [
  "deep_work",
  "errand",
  "admin",
  "creative",
  "social",
  "exercise",
];

/** The written outcome the Pane shows in place of its actions. */
type Outcome = "approved" | "dismissed" | "confirmed";

/** The one write currently in flight; the action row disables the others. */
type Busy = "save" | "approve" | "dismiss" | null;

/**
 * The editable part of a `task` suggestion. Every field maps 1:1 to a key of
 * `SuggestionFieldsPatch`; `repeat` is the editor's rule shape and only becomes
 * a wire payload when the Pane saves.
 */
interface TaskDraft {
  title: string;
  priority: number;
  estimatedMinutes: number | null;
  effortLevel: string | null;
  effortCategory: string | null;
  dueDate: string;
  scheduledDate: string;
  scheduledTime: string;
  repeat: RecurrenceInput | null;
}

export interface SuggestionReviewPayload extends Record<string, unknown> {
  /** The full `SuggestionResponse` snapshot the Conversation seed carries. */
  suggestion: Suggestion;
}

function stringValue(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function numberOrNull(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function taskDraftFromSuggestion(suggestion: Suggestion): TaskDraft {
  const parsedData = suggestion.parsed_data ?? {};
  const priority = numberOrNull(parsedData["priority"]);
  return {
    title:
      stringValue(parsedData["title"]).trim().length > 0
        ? stringValue(parsedData["title"])
        : suggestion.body_text,
    priority:
      priority !== null &&
      Number.isInteger(priority) &&
      priority >= 1 &&
      priority <= 5
        ? priority
        : 3,
    estimatedMinutes: numberOrNull(parsedData["estimated_minutes"]),
    effortLevel:
      typeof parsedData["effort_level"] === "string"
        ? parsedData["effort_level"]
        : null,
    effortCategory:
      typeof parsedData["effort_category"] === "string"
        ? parsedData["effort_category"]
        : null,
    dueDate: stringValue(parsedData["due_date"]),
    scheduledDate: stringValue(parsedData["scheduled_date"]),
    // A stored time may carry seconds ("14:00:00"); the time input wants HH:MM.
    scheduledTime: stringValue(parsedData["scheduled_time"]).slice(0, 5),
    repeat: repeatRuleFromParsedData(parsedData),
  };
}

/** The select's options plus any value the row already carries. */
function optionsWithCurrent(
  values: readonly string[],
  current: string | null,
): string[] {
  if (current === null || values.includes(current)) return [...values];
  return [...values, current];
}

/**
 * The fields the user actually changed, in the PATCH body shape. Only changed
 * keys are sent: the server merges them into `parsed_data`, and `exclude_unset`
 * semantics mean a key the user never touched can never be clobbered.
 */
function buildFieldsPatch(
  base: TaskDraft,
  draft: TaskDraft,
): SuggestionFieldsPatch {
  const patch: SuggestionFieldsPatch = {};
  const title = draft.title.trim();
  if (title !== base.title.trim()) patch.title = title;
  if (draft.priority !== base.priority) patch.priority = draft.priority;
  if (draft.estimatedMinutes !== base.estimatedMinutes) {
    patch.estimated_minutes = draft.estimatedMinutes;
  }
  if (draft.effortLevel !== base.effortLevel) {
    patch.effort_level = draft.effortLevel;
  }
  if (draft.effortCategory !== base.effortCategory) {
    patch.effort_category = draft.effortCategory;
  }
  if (draft.dueDate !== base.dueDate) {
    patch.due_date = draft.dueDate || null;
  }
  if (draft.scheduledDate !== base.scheduledDate) {
    patch.scheduled_date = draft.scheduledDate || null;
  }
  if (draft.scheduledTime !== base.scheduledTime) {
    patch.scheduled_time = draft.scheduledTime || null;
  }
  if (!recurrenceEquals(draft.repeat, base.repeat)) {
    patch.repeat = draft.repeat ? taskRepeatPayload(draft.repeat) : null;
  }
  return patch;
}

/**
 * The `suggestions.review` Pane: the staged suggestion's live review surface.
 *
 * The seed's View Reference carries a full snapshot, overlaid with the pending
 * list so a chat edit (a new `suggestions` Effect) refreshes the Pane. The Pane
 * edits a `task` suggestion field by field through the suggestions REST write,
 * and every other editable type through the existing reparse mutation; Approve
 * and Dismiss stay on the card. Health suggestions render their existing card,
 * and a coaching offer keeps its own approve/dismiss labels.
 */
export function SuggestionReviewView({
  payload,
}: ViewComponentProps<SuggestionReviewPayload>) {
  const snapshot = payload.suggestion;
  // Reads come from the shared bell cache (same pending list, no extra fetch);
  // writes use the Pane-local mutations so a rejected write is reported inline
  // rather than through the bell's native `alert`.
  const { suggestions, loading } = useSuggestions();
  const { approve, dismiss, edit } = useSuggestionReviewActions();
  const queryClient = useQueryClient();

  const live = suggestions.find((suggestion) => suggestion.id === snapshot.id);
  const current = live ?? snapshot;
  const handledElsewhere = !loading && live === undefined;

  // The form state is keyed by the live suggestion: a chat edit (or the
  // server's refreshed row) replaces the inputs, while typing only updates the
  // local draft. No effect is needed to re-seed the form.
  const currentKey = `${current.id}:${JSON.stringify([
    current.body_text,
    current.parsed_data,
  ])}`;

  const baseDraft = taskDraftFromSuggestion(current);
  const [taskForm, setTaskForm] = useState<{
    key: string;
    draft: TaskDraft;
  } | null>(null);
  const draft =
    taskForm !== null && taskForm.key === currentKey
      ? taskForm.draft
      : baseDraft;
  const updateDraft = (next: TaskDraft) =>
    setTaskForm({ key: currentKey, draft: next });

  const [bodyForm, setBodyForm] = useState<{
    key: string;
    text: string;
  } | null>(null);
  const bodyText =
    bodyForm !== null && bodyForm.key === currentKey
      ? bodyForm.text
      : current.body_text;

  const [repeatForm, setRepeatForm] = useState<{
    key: string;
    value: RecurrenceInput;
  } | null>(null);
  const repeatEditorValue =
    repeatForm !== null && repeatForm.key === currentKey
      ? repeatForm.value
      : null;

  // Interaction state is keyed by suggestion id: the Panel Set reuses this
  // component instance when the panel switches to another suggestion, so an
  // outcome, error or busy flag from the previous review must never leak into
  // the next one. The drafts above use `currentKey`; an id is the stable review
  // identity across a chat edit of the same suggestion.
  const [outcomeState, setOutcomeState] = useState<{
    id: string;
    outcome: Outcome;
  } | null>(null);
  const [busyState, setBusyState] = useState<{ id: string; busy: Busy } | null>(
    null,
  );
  const [errorState, setErrorState] = useState<{
    id: string;
    message: string;
  } | null>(null);
  const outcome =
    // Keyed by id so the next review never inherits it, and only while the row
    // is actually gone from the pending list: an undo of a dismiss re-pends the
    // same id, and that must bring the review back instead of a stale "Dismissed".
    outcomeState !== null &&
    outcomeState.id === current.id &&
    live === undefined
      ? outcomeState.outcome
      : null;
  const busy =
    busyState !== null && busyState.id === current.id ? busyState.busy : null;
  const error =
    errorState !== null && errorState.id === current.id
      ? errorState.message
      : null;

  function setBusyFor(id: string, next: Exclude<Busy, null>) {
    setBusyState({ id, busy: next });
  }
  function clearBusy(id: string) {
    setBusyState((previous) =>
      previous !== null && previous.id === id ? null : previous,
    );
  }
  function setErrorFor(id: string, message: string) {
    setErrorState({ id, message });
  }
  function clearError(id: string) {
    setErrorState((previous) =>
      previous !== null && previous.id === id ? null : previous,
    );
  }
  function setOutcomeFor(id: string, next: Outcome) {
    setOutcomeState({ id, outcome: next });
  }

  const isHealth = HEALTH_SUGGESTION_TYPES.has(current.type);
  const isTask = current.type === "task";
  const isCoachingOffer = current.type === COACHING_OFFER;
  const canEditInline = isTask || (!isHealth && !isCoachingOffer);

  const patch = buildFieldsPatch(baseDraft, draft);
  const taskDirty = Object.keys(patch).length > 0;
  const textDirty = bodyText.trim() !== current.body_text.trim();
  const dirty = isTask ? taskDirty : canEditInline && textDirty;

  const savedRepeatLabel = suggestionRepeatLabel(current.parsed_data);
  // The server's label is the wording authority while the rule is untouched;
  // an edited rule shows the editor's own cadence label until it is saved.
  const draftRepeatLabel =
    draft.repeat === null
      ? null
      : recurrenceEquals(draft.repeat, baseDraft.repeat) && savedRepeatLabel
        ? savedRepeatLabel
        : repeatDisplayLabel(draft.repeat);
  const repeatStartDate =
    draft.scheduledDate || draft.dueDate || todayLocalIso();

  async function performSave(): Promise<boolean> {
    clearError(current.id);
    if (isTask) {
      if (!draft.title.trim()) {
        setErrorFor(current.id, "Give this suggestion a title before saving.");
        return false;
      }
      const nextPatch = buildFieldsPatch(baseDraft, draft);
      if (Object.keys(nextPatch).length === 0) return true;
      try {
        await updateSuggestionFields(current.id, nextPatch);
        return true;
      } catch (err) {
        setErrorFor(current.id, apiErrorOf(err).message);
        return false;
      }
    }
    if (!canEditInline || !textDirty) return true;
    if (!bodyText.trim()) {
      setErrorFor(current.id, "Give this suggestion a summary before saving.");
      return false;
    }
    try {
      await edit(current.id, bodyText.trim());
      return true;
    } catch (err) {
      setErrorFor(current.id, apiErrorOf(err).message);
      return false;
    }
  }

  async function handleSave() {
    if (busy !== null) return;
    setBusyFor(current.id, "save");
    try {
      await performSave();
    } finally {
      clearBusy(current.id);
    }
  }

  async function handleApprove() {
    if (busy !== null) return;
    setBusyFor(current.id, "approve");
    clearError(current.id);
    try {
      // A pending edit on the card is part of "approve this": flush it first so
      // the user never loses what they typed.
      if (!(await performSave())) return;
      await approve(current.id);
      if (isCoachingOffer) {
        // Approving an offer seeds the coach's own assistant message; the
        // Conversation cache is client-owned, so refresh it here.
        await queryClient.invalidateQueries({
          queryKey: queryKeys.conversation(),
        });
      }
      setOutcomeFor(current.id, "approved");
    } catch (err) {
      setErrorFor(current.id, apiErrorOf(err).message);
    } finally {
      clearBusy(current.id);
    }
  }

  async function handleDismiss() {
    if (busy !== null) return;
    setBusyFor(current.id, "dismiss");
    clearError(current.id);
    try {
      await dismiss(current.id);
      setOutcomeFor(current.id, "dismissed");
    } catch (err) {
      setErrorFor(current.id, apiErrorOf(err).message);
    } finally {
      clearBusy(current.id);
    }
  }

  function openRepeatEditor() {
    setRepeatForm({
      key: currentKey,
      value: draft.repeat ?? defaultRecurrence(repeatStartDate),
    });
  }

  function commitRepeat() {
    if (repeatForm !== null && repeatForm.key === currentKey) {
      updateDraft({ ...draft, repeat: repeatForm.value });
    }
    setRepeatForm(null);
  }

  function removeRepeat() {
    updateDraft({ ...draft, repeat: null });
    setRepeatForm(null);
  }

  const typeLabel = suggestionTypeLabel(current.type);
  const provenance = suggestionProvenance(
    current.type,
    current.input_source_id,
  );
  const approveLabel = coachingApproveLabel(current.type) ?? "✓ Approve";
  const dismissLabel = coachingDismissLabel(current.type) ?? "Dismiss";

  const meta = (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-2">
        <SectionLabel as="span">{typeLabel}</SectionLabel>
        {provenance && (
          <Text variant="micro" className="text-text-dim">
            · {provenance}
          </Text>
        )}
      </div>
      {current.goal_name && (
        <Text as="p" variant="label" className="text-accent-gold">
          ↳ linked to {current.goal_name}
        </Text>
      )}
    </div>
  );

  if (outcome !== null || handledElsewhere) {
    return (
      <div className="space-y-4" data-testid="suggestion-review-view">
        {meta}
        <Text as="p" variant="body" className="text-text-muted">
          {outcome === "dismissed"
            ? "Dismissed."
            : outcome === "confirmed"
              ? "Confirmed."
              : outcome === "approved"
                ? "Approved."
                : "This suggestion is no longer pending."}
        </Text>
      </div>
    );
  }

  const titleId = `suggestion-${current.id}-title`;
  const priorityId = `suggestion-${current.id}-priority`;
  const estimateId = `suggestion-${current.id}-estimate`;
  const effortLevelId = `suggestion-${current.id}-effort-level`;
  const effortCategoryId = `suggestion-${current.id}-effort-category`;
  const dueDateId = `suggestion-${current.id}-due-date`;
  const scheduledDateId = `suggestion-${current.id}-scheduled-date`;
  const scheduledTimeId = `suggestion-${current.id}-scheduled-time`;
  const summaryId = `suggestion-${current.id}-summary`;

  return (
    <div className="space-y-4" data-testid="suggestion-review-view">
      {meta}

      {isTask ? (
        <div className="space-y-3">
          <Field label="Title" htmlFor={titleId}>
            <Input
              id={titleId}
              value={draft.title}
              onChange={(event) =>
                updateDraft({ ...draft, title: event.target.value })
              }
            />
          </Field>

          <div className="grid grid-cols-2 gap-3">
            <Field label="Priority" htmlFor={priorityId}>
              <Select
                id={priorityId}
                value={String(draft.priority)}
                onChange={(event) =>
                  updateDraft({
                    ...draft,
                    priority: Number(event.target.value),
                  })
                }
              >
                {PRIORITIES.map((priority) => (
                  <option key={priority} value={priority}>
                    P{priority}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Estimate (min)" htmlFor={estimateId}>
              <Input
                id={estimateId}
                type="number"
                min="1"
                value={draft.estimatedMinutes ?? ""}
                onChange={(event) => {
                  const parsed = Number.parseInt(event.target.value, 10);
                  updateDraft({
                    ...draft,
                    estimatedMinutes:
                      Number.isFinite(parsed) && parsed > 0 ? parsed : null,
                  });
                }}
              />
            </Field>
            <Field label="Effort level" htmlFor={effortLevelId}>
              <Select
                id={effortLevelId}
                value={draft.effortLevel ?? ""}
                onChange={(event) =>
                  updateDraft({
                    ...draft,
                    effortLevel: event.target.value || null,
                  })
                }
              >
                <option value="">Not set</option>
                {optionsWithCurrent(EFFORT_LEVELS, draft.effortLevel).map(
                  (value) => (
                    <option key={value} value={value}>
                      {value}
                    </option>
                  ),
                )}
              </Select>
            </Field>
            <Field label="Effort category" htmlFor={effortCategoryId}>
              <Select
                id={effortCategoryId}
                value={draft.effortCategory ?? ""}
                onChange={(event) =>
                  updateDraft({
                    ...draft,
                    effortCategory: event.target.value || null,
                  })
                }
              >
                <option value="">Not set</option>
                {optionsWithCurrent(
                  EFFORT_CATEGORIES,
                  draft.effortCategory,
                ).map((value) => (
                  <option key={value} value={value}>
                    {value.replace(/_/g, " ")}
                  </option>
                ))}
              </Select>
            </Field>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <Field label="Due date" htmlFor={dueDateId}>
              <Input
                id={dueDateId}
                type="date"
                value={draft.dueDate}
                onChange={(event) =>
                  updateDraft({ ...draft, dueDate: event.target.value })
                }
              />
            </Field>
            <Field label="Scheduled date" htmlFor={scheduledDateId}>
              <Input
                id={scheduledDateId}
                type="date"
                value={draft.scheduledDate}
                onChange={(event) => {
                  const value = event.target.value;
                  updateDraft({
                    ...draft,
                    scheduledDate: value,
                    // A time without a day cannot be scheduled; clear both.
                    ...(value ? {} : { scheduledTime: "" }),
                  });
                }}
              />
            </Field>
            <Field label="Scheduled time" htmlFor={scheduledTimeId}>
              <Input
                id={scheduledTimeId}
                type="time"
                value={draft.scheduledTime}
                onChange={(event) =>
                  updateDraft({ ...draft, scheduledTime: event.target.value })
                }
              />
            </Field>
          </div>

          <div>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              fullWidth
              aria-label="Repeat"
              onClick={openRepeatEditor}
            >
              <span className="flex w-full items-center justify-between">
                <span className="text-micro uppercase tracking-label text-text-dim">
                  Repeat
                </span>
                <span className="text-text-primary">
                  {draftRepeatLabel ? `↻ ${draftRepeatLabel}` : "Add repeat"}
                </span>
              </span>
            </Button>
            {repeatEditorValue && (
              <div className="mt-2">
                <RepeatEditor
                  value={repeatEditorValue}
                  startDate={repeatStartDate}
                  onChange={(value) =>
                    setRepeatForm({ key: currentKey, value })
                  }
                  onSave={commitRepeat}
                  onRemove={removeRepeat}
                  onCancel={() => setRepeatForm(null)}
                />
              </div>
            )}
          </div>

          <TaskProvenance parsedData={current.parsed_data} />
        </div>
      ) : isHealth ? (
        <HealthSuggestionCard
          suggestion={current}
          onDismiss={() => void handleDismiss()}
          onConfirmed={() => setOutcomeFor(current.id, "confirmed")}
        />
      ) : isCoachingOffer ? (
        <Text as="p" variant="prose">
          {current.body_text}
        </Text>
      ) : (
        <div className="space-y-3">
          <Field label="What Jarvis understood" htmlFor={summaryId}>
            <Textarea
              id={summaryId}
              rows={3}
              value={bodyText}
              onChange={(event) =>
                setBodyForm({ key: currentKey, text: event.target.value })
              }
            />
          </Field>
          <div className="rounded-md border border-border-subtle bg-bg-page p-3">
            <SuggestionDetails suggestion={current} />
          </div>
        </div>
      )}

      {error && (
        <Text as="p" role="alert" variant="label" className="text-accent-red">
          {error}
        </Text>
      )}

      {!isHealth && (
        <div className="flex flex-wrap items-center gap-2 border-t border-border-subtle pt-3">
          {canEditInline && (
            <Button
              variant="ghost"
              size="sm"
              disabled={busy !== null || !dirty}
              loading={busy === "save"}
              onClick={() => void handleSave()}
            >
              Save changes
            </Button>
          )}
          <Button
            disabled={busy !== null && busy !== "approve"}
            loading={busy === "approve"}
            onClick={() => void handleApprove()}
          >
            {approveLabel}
          </Button>
          <Button
            variant="ghost"
            disabled={busy !== null && busy !== "dismiss"}
            loading={busy === "dismiss"}
            onClick={() => void handleDismiss()}
          >
            {dismissLabel}
          </Button>
        </div>
      )}
    </div>
  );
}
