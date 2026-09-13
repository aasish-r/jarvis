import { useState } from "react";
import { Button, Field, Input, Select } from "../ui";
import type { ViewComponentProps } from "./registry";
import { useViewActions } from "./ViewActionsContext";

export interface SleepLogEntry {
  id: string;
  date: string;
  bed_time?: string | null;
  wake_time?: string | null;
  quality_score?: number | null;
  nap_minutes?: number | null;
  notes?: string | null;
}

export interface SleepViewPayload extends Record<string, unknown> {
  logs: SleepLogEntry[];
}

function localDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, (m ?? 1) - 1, d ?? 1).toLocaleDateString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
}

function clock(value?: string | null): string | null {
  if (!value) return null;
  return value.slice(0, 5);
}

function sleepWindow(entry: SleepLogEntry): string | null {
  if (!entry.bed_time && !entry.wake_time) return null;
  return `${clock(entry.bed_time) ?? "?"} – ${clock(entry.wake_time) ?? "?"}`;
}

interface SleepDraft {
  bed_time: string;
  wake_time: string;
  quality_score: string;
  nap_minutes: string;
}

const EMPTY_DRAFT: SleepDraft = {
  bed_time: "",
  wake_time: "",
  quality_score: "",
  nap_minutes: "",
};

export function SleepView({
  payload,
  componentId,
  actions,
}: ViewComponentProps<SleepViewPayload>) {
  const viewActions = useViewActions();
  const logAction = componentId && viewActions ? actions?.log : undefined;
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [logged, setLogged] = useState(false);
  const [draft, setDraft] = useState<SleepDraft>(EMPTY_DRAFT);
  const logs = payload.logs ?? [];

  function update<K extends keyof SleepDraft>(key: K, value: SleepDraft[K]) {
    setDraft((prev) => ({ ...prev, [key]: value }));
  }

  async function submit() {
    if (!viewActions || !componentId) return;
    const params: Record<string, unknown> = {};
    if (draft.bed_time) params.bed_time = draft.bed_time;
    if (draft.wake_time) params.wake_time = draft.wake_time;
    if (draft.quality_score) params.quality_score = Number(draft.quality_score);
    if (draft.nap_minutes) params.nap_minutes = Number(draft.nap_minutes);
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

  const canSubmit =
    Boolean(draft.bed_time || draft.wake_time || draft.quality_score) && !busy;

  return (
    <section data-testid="sleep-view" className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-xs uppercase tracking-wide text-text-dim">Sleep</h3>
        {logAction && !open && (
          <Button
            variant="ghost"
            size="sm"
            data-testid="sleep-log-toggle"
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
          data-testid="sleep-log-form"
          className="space-y-2 rounded-md border border-border-subtle bg-bg-card px-3 py-3"
          onSubmit={(event) => {
            event.preventDefault();
            void submit();
          }}
        >
          <div className="grid grid-cols-2 gap-2">
            <Field label="Bed time" htmlFor="sleep-log-bed">
              <Input
                id="sleep-log-bed"
                type="time"
                data-testid="sleep-log-bed"
                value={draft.bed_time}
                onChange={(event) => update("bed_time", event.currentTarget.value)}
              />
            </Field>
            <Field label="Wake time" htmlFor="sleep-log-wake">
              <Input
                id="sleep-log-wake"
                type="time"
                data-testid="sleep-log-wake"
                value={draft.wake_time}
                onChange={(event) => update("wake_time", event.currentTarget.value)}
              />
            </Field>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <Field label="Quality" htmlFor="sleep-log-quality">
              <Select
                id="sleep-log-quality"
                data-testid="sleep-log-quality"
                value={draft.quality_score}
                onChange={(event) =>
                  update("quality_score", event.currentTarget.value)
                }
              >
                <option value="">Not rated</option>
                {[1, 2, 3, 4, 5].map((score) => (
                  <option key={score} value={score}>
                    {score}/5
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Nap (min)" htmlFor="sleep-log-nap">
              <Input
                id="sleep-log-nap"
                type="number"
                min={0}
                data-testid="sleep-log-nap"
                value={draft.nap_minutes}
                onChange={(event) => update("nap_minutes", event.currentTarget.value)}
              />
            </Field>
          </div>
          <div className="flex items-center justify-end gap-1">
            <Button variant="ghost" size="sm" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button
              size="sm"
              type="submit"
              disabled={!canSubmit}
              loading={busy}
              data-testid="sleep-log-save"
            >
              Save
            </Button>
          </div>
        </form>
      )}

      {logs.length === 0 ? (
        <p className="text-sm italic text-text-dim">No sleep logged yet.</p>
      ) : (
        <ul className="space-y-2">
          {logs.map((entry) => (
            <li
              key={entry.id}
              className="rounded-md border border-border-subtle bg-bg-card px-3 py-2 shadow-sm"
            >
              <div className="flex items-baseline justify-between gap-2">
                <p className="text-sm text-text-primary">{localDate(entry.date)}</p>
                <span className="text-label text-text-dim">
                  {entry.quality_score != null
                    ? `quality ${entry.quality_score}/5`
                    : ""}
                </span>
              </div>
              <div className="mt-0.5 flex flex-wrap items-center gap-2 text-label text-text-secondary">
                {sleepWindow(entry) && <span>{sleepWindow(entry)}</span>}
                {entry.nap_minutes != null && entry.nap_minutes > 0 && (
                  <span>nap {entry.nap_minutes}m</span>
                )}
              </div>
              {entry.notes && (
                <p className="mt-1 text-label italic text-text-dim">
                  {entry.notes}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
