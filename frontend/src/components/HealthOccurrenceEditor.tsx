import { useState } from "react";
import { useHealthProfile } from "../contexts/HealthProfileContext";
import { useHealthApi } from "../hooks/useHealthApi";
import type { HealthOccurrence, HealthOccurrencePatch } from "../types/health";

export function HealthOccurrenceEditor({
  occurrence,
  onChanged,
}: {
  occurrence: HealthOccurrence;
  onChanged: () => void;
}) {
  const { canManageRecords } = useHealthProfile();
  const api = useHealthApi();
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string>();
  const [values, setValues] = useState<HealthOccurrencePatch>({
    start_date: occurrence.start_date,
    end_date: occurrence.end_date,
    time_of_day: occurrence.time_of_day,
    duration_text: occurrence.duration_text,
    severity: occurrence.severity,
    body_area: occurrence.body_area,
    impact: occurrence.impact,
    accompanying: occurrence.accompanying,
    user_context: occurrence.user_context,
    things_tried: occurrence.things_tried,
    reported_response: occurrence.reported_response,
    note: occurrence.note,
  });
  const change = (
    key: keyof HealthOccurrencePatch,
    value: string | number | null,
  ) => setValues((all) => ({ ...all, [key]: value }));
  const inputClass =
    "mt-1 block w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-xs text-text-primary outline-none focus:border-accent-umber";
  const save = async () => {
    setError(undefined);
    try {
      await api.patchHealthOccurrence(occurrence.id, values);
      setEditing(false);
      onChanged();
    } catch (error) {
      setError(api.errorMessage(error));
    }
  };
  const remove = async () => {
    setError(undefined);
    try {
      await api.deleteHealthOccurrence(occurrence.id);
      onChanged();
    } catch (error) {
      setError(api.errorMessage(error));
    }
  };
  if (!canManageRecords) return null;
  if (!editing)
    return (
      <button
        type="button"
        className="text-xs text-text-secondary underline underline-offset-2 hover:text-text-primary"
        onClick={() => setEditing(true)}
      >
        Edit occurrence
      </button>
    );
  return (
    <div className="mt-3 grid gap-3 rounded-lg border border-border-subtle bg-bg-card p-3 text-xs sm:grid-cols-2">
      <label className="font-medium text-text-muted">
        Start date
        <input
          aria-label="Start date"
          type="date"
          value={values.start_date ?? ""}
          onChange={(e) => change("start_date", e.target.value)}
          className={inputClass}
        />
      </label>
      <label className="font-medium text-text-muted">
        End date
        <input
          aria-label="End date"
          type="date"
          value={values.end_date ?? ""}
          onChange={(e) => change("end_date", e.target.value || null)}
          className={inputClass}
        />
      </label>
      <label className="font-medium text-text-muted">
        Time
        <input
          aria-label="Time"
          type="time"
          value={values.time_of_day ?? ""}
          onChange={(e) => change("time_of_day", e.target.value || null)}
          className={inputClass}
        />
      </label>
      <label className="font-medium text-text-muted">
        Duration
        <input
          aria-label="Duration"
          value={values.duration_text ?? ""}
          onChange={(e) => change("duration_text", e.target.value || null)}
          className={inputClass}
        />
      </label>
      <label className="font-medium text-text-muted">
        Severity
        <input
          aria-label="Severity"
          type="number"
          min="1"
          max="10"
          value={values.severity ?? ""}
          onChange={(e) =>
            change("severity", e.target.value ? Number(e.target.value) : null)
          }
          className={inputClass}
        />
      </label>
      {(
        [
          "body_area",
          "impact",
          "accompanying",
          "user_context",
          "things_tried",
          "reported_response",
        ] as const
      ).map((key) => (
        <label key={key} className="font-medium text-text-muted">
          {key.replaceAll("_", " ")}
          <input
            aria-label={key.replaceAll("_", " ")}
            value={values[key] ?? ""}
            onChange={(e) => change(key, e.target.value || null)}
            className={inputClass}
          />
        </label>
      ))}
      <label className="font-medium text-text-muted sm:col-span-2">
        Occurrence notes
        <textarea
          aria-label="Occurrence notes"
          value={values.note ?? ""}
          onChange={(e) => change("note", e.target.value || null)}
          className={inputClass}
        />
      </label>
      {error && (
        <p role="alert" className="text-accent-red sm:col-span-2">
          {error}
        </p>
      )}
      <div className="flex items-center justify-end gap-2 border-t border-border-subtle pt-3 sm:col-span-2">
        <button
          type="button"
          onClick={() => void remove()}
          className="rounded-md px-3 py-2 text-xs text-accent-red hover:bg-danger-bg"
        >
          Delete occurrence
        </button>
        <button
          type="button"
          onClick={() => void save()}
          className="rounded-md bg-bg-button-primary px-3 py-2 text-xs text-text-oncard-dark"
        >
          Save
        </button>
      </div>
    </div>
  );
}
