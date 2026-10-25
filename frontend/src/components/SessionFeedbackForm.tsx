import { useState } from "react";
import {
  createFocusCheckin,
  createSessionFeedback,
  markSessionDone,
} from "../api/sessionFeedback";
import { SectionLabel, Text } from "../ui";
import type {
  SessionFeedbackOut,
  SlotTaskRef,
  TimeBlockOut,
} from "../types/planner";

export interface SessionResolutionSubmission {
  /** The session was done; a drop is the block's own cancel gesture. */
  outcome: "done";
  focus_rating: number | null;
  work_rating: number | null;
  note: string | null;
}

interface Props {
  blockId: string;
  blockStatus?: TimeBlockOut["status"];
  mode?: "resolution" | "focus_checkin";
  /** The block's attached tasks, shown read-only above the ratings. */
  tasks?: SlotTaskRef[];
  /**
   * When provided, the form hands the resolution to the caller instead of
   * writing through the direct session-feedback API. The session-resolution
   * View Component uses this to route the write through the trust spine.
   */
  onSubmit?: (submission: SessionResolutionSubmission) => Promise<void>;
  onSaved?: (feedback: SessionFeedbackOut) => void;
  onClose?: () => void;
}

const RATINGS = [1, 2, 3, 4, 5] as const;

function RatingRow({
  label,
  value,
  onChange,
}: {
  label: string;
  value: number | null;
  onChange: (value: number) => void;
}) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-xs text-text-muted">{label}</span>
      <div className="flex gap-1">
        {RATINGS.map((rating) => (
          <button
            key={rating}
            type="button"
            aria-label={`${label} ${rating}`}
            onClick={() => onChange(rating)}
            className={`h-7 w-7 rounded text-xs transition-colors ${
              value === rating
                ? "bg-accent-gold text-bg-card"
                : "bg-bg-chip text-text-muted hover:text-text-primary"
            }`}
          >
            {rating}
          </button>
        ))}
      </div>
    </div>
  );
}

/**
 * The session check-in: the optional focus check-in opened by the tick on a
 * focus block (ratings + note, skippable) and the stricter resolution form the
 * session-resolution Pane hands to the trust spine. There is no "missed"
 * outcome any more — dropping a block is the block's own cancel gesture.
 */
export function SessionFeedbackForm({
  blockId,
  blockStatus = "planned",
  mode = "resolution",
  tasks = [],
  onSubmit,
  onSaved,
  onClose,
}: Props) {
  const [focus, setFocus] = useState<number | null>(null);
  const [work, setWork] = useState<number | null>(null);
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isFocusCheckin = mode === "focus_checkin";
  const canSubmit = isFocusCheckin
    ? !saving
    : !saving && focus !== null && work !== null;

  async function handleSubmit() {
    if (!canSubmit) return;
    setSaving(true);
    setError(null);
    try {
      const trimmedNote = note.trim() || null;
      if (onSubmit) {
        await onSubmit({
          outcome: "done",
          focus_rating: focus,
          work_rating: work,
          note: trimmedNote,
        });
        return;
      }
      if (!isFocusCheckin && blockStatus === "planned") {
        await markSessionDone(blockId);
      }
      const feedback = await (
        isFocusCheckin ? createFocusCheckin : createSessionFeedback
      )(
        blockId,
        isFocusCheckin
          ? { focus_rating: focus, work_rating: work, note: trimmedNote }
          : {
              focus_rating: focus!,
              work_rating: work!,
              note: trimmedNote,
            },
      );
      onSaved?.(feedback);
    } catch {
      setError("Could not save feedback. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="rounded-lg border border-border-default bg-bg-card p-4 md:p-5">
      {tasks.length > 0 && (
        <div className="mb-4" data-testid="session-tasks">
          <SectionLabel className="mb-1">In this block</SectionLabel>
          <ul className="space-y-0.5">
            {tasks.map((task) => (
              <Text
                as="li"
                key={task.id}
                variant="body-strong"
                className="truncate"
                title={task.title}
              >
                {task.title}
              </Text>
            ))}
          </ul>
        </div>
      )}
      <div className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <RatingRow label="Focus quality" value={focus} onChange={setFocus} />
          <RatingRow label="Work done" value={work} onChange={setWork} />
        </div>
        <textarea
          className="min-h-[92px] w-full rounded-lg border border-border-default bg-bg-page p-3 text-sm text-text-primary outline-none focus:border-accent-gold"
          placeholder={
            isFocusCheckin
              ? "What helped or blocked you?"
              : "Optional note: what helped or blocked you?"
          }
          value={note}
          onChange={(event) => setNote(event.target.value)}
        />
      </div>

      {error && (
        <span className="mt-3 block text-xs text-accent-red">{error}</span>
      )}
      <div className="mt-4 flex justify-end gap-2">
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="rounded-md border border-border-default px-3 py-1.5 text-sm text-text-muted hover:text-text-primary"
          >
            {isFocusCheckin ? "Skip" : "Cancel"}
          </button>
        )}
        <button
          type="button"
          disabled={!canSubmit}
          onClick={handleSubmit}
          className="rounded-md bg-bg-button-primary px-3 py-1.5 text-sm text-text-oncard-dark disabled:opacity-40"
        >
          Save
        </button>
      </div>
    </div>
  );
}
