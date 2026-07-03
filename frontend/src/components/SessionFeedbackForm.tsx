import { useState } from "react";
import { createSessionFeedback } from "../api/sessionFeedback";
import type { SessionFeedbackOut } from "../types/api";

interface Props {
  blockId: string;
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
            className={`h-7 w-7 rounded text-xs ${
              value === rating
                ? "bg-accent-gold text-bg-card"
                : "bg-bg-chip text-text-muted"
            }`}
          >
            {rating}
          </button>
        ))}
      </div>
    </div>
  );
}

export function SessionFeedbackForm({ blockId, onSaved, onClose }: Props) {
  const [focus, setFocus] = useState<number | null>(null);
  const [work, setWork] = useState<number | null>(null);
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const canSubmit = focus !== null && work !== null && !saving;

  async function handleSubmit() {
    if (!canSubmit) return;
    setSaving(true);
    setError(null);
    try {
      const feedback = await createSessionFeedback(blockId, {
        focus_rating: focus,
        work_rating: work,
        note: note.trim() || null,
      });
      onSaved?.(feedback);
    } catch {
      setError("Could not save feedback. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="flex flex-col gap-3 p-3">
      <RatingRow label="Focus quality" value={focus} onChange={setFocus} />
      <RatingRow label="Work done" value={work} onChange={setWork} />
      <textarea
        className="min-h-[60px] rounded border border-bg-chip bg-bg-card p-2 text-sm"
        placeholder="What could have gone better? (optional)"
        value={note}
        onChange={(event) => setNote(event.target.value)}
      />
      {error && <span className="text-xs text-accent-red">{error}</span>}
      <div className="flex justify-end gap-2">
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="rounded px-3 py-1 text-sm text-text-muted"
          >
            Cancel
          </button>
        )}
        <button
          type="button"
          disabled={!canSubmit}
          onClick={handleSubmit}
          className="rounded bg-accent-gold px-3 py-1 text-sm text-bg-card disabled:opacity-40"
        >
          Save
        </button>
      </div>
    </div>
  );
}
