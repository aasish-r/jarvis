import { useState } from "react";
import {
  createFocusCheckin,
  createSessionFeedback,
  markSessionDone,
  markSessionMissed,
} from "../api/sessionFeedback";
import type {
  SessionFeedbackOut,
  SessionMissedReason,
  TimeBlockOut,
} from "../types/planner";

export interface SessionResolutionSubmission {
  outcome: "done" | "missed";
  focus_rating: number | null;
  work_rating: number | null;
  missed_reason: SessionMissedReason | null;
  note: string | null;
}

interface Props {
  blockId: string;
  blockStatus?: TimeBlockOut["status"];
  mode?: "resolution" | "focus_checkin";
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
const MISSED_REASONS: Array<{ value: SessionMissedReason; label: string }> = [
  { value: "tired", label: "Tired" },
  { value: "interrupted", label: "Interrupted" },
  { value: "avoiding", label: "Avoiding" },
  { value: "unclear_what_to_do", label: "Unclear what to do" },
  { value: "chose_something_else", label: "Chose something else" },
];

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

export function SessionFeedbackForm({
  blockId,
  blockStatus = "planned",
  mode = "resolution",
  onSubmit,
  onSaved,
  onClose,
}: Props) {
  const lockedOutcome =
    blockStatus === "done" || blockStatus === "missed" ? blockStatus : null;
  const [outcome, setOutcome] = useState<"done" | "missed" | null>(
    lockedOutcome,
  );
  const [focus, setFocus] = useState<number | null>(null);
  const [work, setWork] = useState<number | null>(null);
  const [missedReason, setMissedReason] = useState<SessionMissedReason | null>(
    null,
  );
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isFocusCheckin = mode === "focus_checkin";
  const canSubmit = isFocusCheckin
    ? !saving
    : !saving &&
      outcome !== null &&
      (outcome === "done"
        ? focus !== null && work !== null
        : missedReason !== null);

  async function handleSubmit() {
    if (!canSubmit || (!isFocusCheckin && outcome === null)) return;
    setSaving(true);
    setError(null);
    try {
      if (onSubmit) {
        if (isFocusCheckin || outcome === null) return;
        await onSubmit({
          outcome,
          focus_rating: outcome === "done" ? focus : null,
          work_rating: outcome === "done" ? work : null,
          missed_reason: outcome === "missed" ? missedReason : null,
          note: note.trim() || null,
        });
        return;
      }
      if (!isFocusCheckin && outcome === "done" && blockStatus === "planned") {
        await markSessionDone(blockId);
      }
      if (
        !isFocusCheckin &&
        outcome === "missed" &&
        blockStatus === "planned"
      ) {
        await markSessionMissed(blockId);
      }
      const feedback = await (
        isFocusCheckin ? createFocusCheckin : createSessionFeedback
      )(
        blockId,
        isFocusCheckin
          ? {
              focus_rating: focus,
              work_rating: work,
              note: note.trim() || null,
            }
          : outcome === "done"
            ? {
                focus_rating: focus!,
                work_rating: work!,
                note: note.trim() || null,
              }
            : {
                missed_reason: missedReason!,
                note: note.trim() || null,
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
      {!isFocusCheckin && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-micro uppercase tracking-label text-text-dim">
            Outcome
          </span>
          <div className="flex gap-2">
            {(["done", "missed"] as const).map((choice) => (
              <button
                key={choice}
                type="button"
                disabled={lockedOutcome !== null && lockedOutcome !== choice}
                onClick={() => {
                  if (lockedOutcome !== null && lockedOutcome !== choice)
                    return;
                  setOutcome(choice);
                  setError(null);
                }}
                className={`rounded-full border px-3 py-1 text-label transition-colors ${
                  outcome === choice
                    ? "border-accent-gold bg-accent-gold-pale text-text-primary"
                    : "border-border-default bg-bg-page text-text-muted hover:text-text-primary"
                } ${lockedOutcome !== null && lockedOutcome !== choice ? "opacity-50" : ""}`}
              >
                {choice === "done" ? "Done" : "Missed"}
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="mt-4 space-y-4">
        {isFocusCheckin || outcome === "done" ? (
          <>
            <div className="grid gap-3 sm:grid-cols-2">
              <RatingRow
                label="Focus quality"
                value={focus}
                onChange={setFocus}
              />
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
          </>
        ) : outcome === "missed" ? (
          <>
            <div>
              <span className="text-xs text-text-muted">
                Why was it missed?
              </span>
              <div className="mt-2 flex flex-wrap gap-2">
                {MISSED_REASONS.map((reason) => (
                  <button
                    key={reason.value}
                    type="button"
                    onClick={() => {
                      setMissedReason(reason.value);
                      setError(null);
                    }}
                    className={`rounded-full border px-3 py-1 text-label transition-colors ${
                      missedReason === reason.value
                        ? "border-accent-gold bg-accent-gold-pale text-text-primary"
                        : "border-border-default bg-bg-page text-text-muted hover:text-text-primary"
                    }`}
                  >
                    {reason.label}
                  </button>
                ))}
              </div>
            </div>
            <textarea
              className="min-h-[92px] w-full rounded-lg border border-border-default bg-bg-page p-3 text-sm text-text-primary outline-none focus:border-accent-gold"
              placeholder="What happened, and what should change next time?"
              value={note}
              onChange={(event) => setNote(event.target.value)}
            />
          </>
        ) : (
          <p className="text-sm text-text-muted">
            Choose Done or Missed to continue.
          </p>
        )}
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
            Cancel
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
