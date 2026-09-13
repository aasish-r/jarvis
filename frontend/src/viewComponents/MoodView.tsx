import { useState } from "react";
import { Button, Field, Input, Select } from "../ui";
import type { ViewComponentProps } from "./registry";
import { useViewActions } from "./ViewActionsContext";

export interface MoodLogEntry {
  id: string;
  date: string;
  session_type: string;
  mood_score?: number | null;
  energy_level?: number | null;
  duration_minutes?: number | null;
  flow_state?: boolean | null;
  emotional_notes?: string | null;
}

export interface MoodViewPayload extends Record<string, unknown> {
  logs: MoodLogEntry[];
}

const SESSION_TYPES = [
  "mood check-in",
  "meditation",
  "journaling",
  "therapy",
  "breathwork",
];

function humanize(value: string): string {
  return value.replace(/_/g, " ");
}

function localDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, (m ?? 1) - 1, d ?? 1).toLocaleDateString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
}

interface MoodDraft {
  session_type: string;
  mood_score: string;
  energy_level: string;
  duration_minutes: string;
  emotional_notes: string;
}

const EMPTY_DRAFT: MoodDraft = {
  session_type: SESSION_TYPES[0],
  mood_score: "",
  energy_level: "",
  duration_minutes: "",
  emotional_notes: "",
};

const SCORES = Array.from({ length: 10 }, (_, index) => index + 1);

export function MoodView({
  payload,
  componentId,
  actions,
}: ViewComponentProps<MoodViewPayload>) {
  const viewActions = useViewActions();
  const logAction = componentId && viewActions ? actions?.log : undefined;
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [logged, setLogged] = useState(false);
  const [draft, setDraft] = useState<MoodDraft>(EMPTY_DRAFT);
  const logs = payload.logs ?? [];

  function update<K extends keyof MoodDraft>(key: K, value: MoodDraft[K]) {
    setDraft((prev) => ({ ...prev, [key]: value }));
  }

  async function submit() {
    if (!viewActions || !componentId) return;
    const params: Record<string, unknown> = {
      session_type: draft.session_type,
    };
    if (draft.mood_score) params.mood_score = Number(draft.mood_score);
    if (draft.energy_level) params.energy_level = Number(draft.energy_level);
    if (draft.duration_minutes)
      params.duration_minutes = Number(draft.duration_minutes);
    if (draft.emotional_notes.trim())
      params.emotional_notes = draft.emotional_notes.trim();
    setBusy(true);
    try {
      await viewActions.invokeAction(componentId, "log", params);
      setLogged(true);
      setDraft(EMPTY_DRAFT);
      setOpen(false);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section data-testid="mood-view" className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-xs uppercase tracking-wide text-text-dim">Mood</h3>
        {logAction && !open && (
          <Button
            variant="ghost"
            size="sm"
            data-testid="mood-log-toggle"
            onClick={() => {
              setLogged(false);
              setOpen(true);
            }}
          >
            {logged ? "Logged" : logAction.label}
          </Button>
        )}
      </div>

      {open && (
        <form
          data-testid="mood-log-form"
          className="space-y-2 rounded-md border border-border-subtle bg-bg-card px-3 py-3"
          onSubmit={(event) => {
            event.preventDefault();
            void submit();
          }}
        >
          <Field label="Session" htmlFor="mood-log-session-type">
            <Select
              id="mood-log-session-type"
              data-testid="mood-log-session-type"
              value={draft.session_type}
              onChange={(event) =>
                update("session_type", event.currentTarget.value)
              }
            >
              {SESSION_TYPES.map((sessionType) => (
                <option key={sessionType} value={sessionType}>
                  {humanize(sessionType)}
                </option>
              ))}
            </Select>
          </Field>
          <div className="grid grid-cols-3 gap-2">
            <Field label="Mood" htmlFor="mood-log-mood">
              <Select
                id="mood-log-mood"
                data-testid="mood-log-mood"
                value={draft.mood_score}
                onChange={(event) => update("mood_score", event.currentTarget.value)}
              >
                <option value="">—</option>
                {SCORES.map((score) => (
                  <option key={score} value={score}>
                    {score}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Energy" htmlFor="mood-log-energy">
              <Select
                id="mood-log-energy"
                data-testid="mood-log-energy"
                value={draft.energy_level}
                onChange={(event) =>
                  update("energy_level", event.currentTarget.value)
                }
              >
                <option value="">—</option>
                {SCORES.map((score) => (
                  <option key={score} value={score}>
                    {score}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Minutes" htmlFor="mood-log-duration">
              <Input
                id="mood-log-duration"
                type="number"
                min={1}
                data-testid="mood-log-duration"
                value={draft.duration_minutes}
                onChange={(event) =>
                  update("duration_minutes", event.currentTarget.value)
                }
              />
            </Field>
          </div>
          <Field label="Notes" htmlFor="mood-log-notes">
            <Input
              id="mood-log-notes"
              data-testid="mood-log-notes"
              value={draft.emotional_notes}
              onChange={(event) =>
                update("emotional_notes", event.currentTarget.value)
              }
            />
          </Field>
          <div className="flex items-center justify-end gap-1">
            <Button variant="ghost" size="sm" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button
              size="sm"
              type="submit"
              disabled={busy}
              loading={busy}
              data-testid="mood-log-save"
            >
              Save
            </Button>
          </div>
        </form>
      )}

      {logs.length === 0 ? (
        <p className="text-sm italic text-text-dim">No mood logged yet.</p>
      ) : (
        <ul className="space-y-2">
          {logs.map((entry) => (
            <li
              key={entry.id}
              className="rounded-md border border-border-subtle bg-bg-card px-3 py-2 shadow-sm"
            >
              <div className="flex items-baseline justify-between gap-2">
                <p className="text-sm text-text-primary">
                  {humanize(entry.session_type)}
                </p>
                {entry.mood_score != null && (
                  <span className="text-label text-text-dim">
                    mood {entry.mood_score}/10
                  </span>
                )}
              </div>
              <div className="mt-0.5 flex flex-wrap items-center gap-2 text-label text-text-secondary">
                <span>{localDate(entry.date)}</span>
                {entry.energy_level != null && (
                  <span>energy {entry.energy_level}/10</span>
                )}
                {entry.duration_minutes != null && (
                  <span>{entry.duration_minutes}m</span>
                )}
              </div>
              {entry.emotional_notes && (
                <p className="mt-1 text-label italic text-text-dim">
                  {entry.emotional_notes}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
