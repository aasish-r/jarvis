import { useState } from "react";
import { DateStrip } from "./DateStrip";
import { usePeriod } from "../hooks/usePeriod";
import { todayLocalIso } from "../lib/dates";
import type { PeriodFlow } from "../types/health";

const flows: { value: PeriodFlow; label: string }[] = [
  { value: "spotting", label: "Spotting" }, { value: "light", label: "Light" },
  { value: "medium", label: "Medium" }, { value: "heavy", label: "Heavy" },
];

type Draft = { flow?: PeriodFlow; note: string };

export function PeriodTab() {
  const [selectedDate, setSelectedDate] = useState(todayLocalIso());
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [error, setError] = useState("");
  const { days, save, remove } = usePeriod(selectedDate);
  const saved = days.find((day) => day.date === selectedDate);
  const draft = drafts[selectedDate] ?? (saved ? { flow: saved.flow, note: saved.note ?? "" } : { note: "" });

  function update(next: Partial<Draft>) {
    setDrafts((current) => ({ ...current, [selectedDate]: { ...draft, ...next } }));
  }

  async function saveFlow(flow: PeriodFlow, note = draft.note) {
    update({ flow, note });
    setError("");
    try {
      await save.mutateAsync({ date: selectedDate, payload: { date: selectedDate, flow, note: note || null } });
    } catch {
      setError("Could not save. Try again.");
    }
  }

  async function clear() {
    setError("");
    try {
      await remove.mutateAsync(selectedDate);
      update({ flow: undefined, note: "" });
    } catch {
      setError("Could not save. Try again.");
    }
  }

  return <section className="max-w-2xl space-y-4">
    <DateStrip entryDates={new Set(days.map((day) => day.date))} selectedDate={selectedDate} onSelect={setSelectedDate} allNavigable />
    <div className="rounded-md border border-border-subtle bg-bg-card p-4 space-y-3">
      <h2 className="font-serif text-xl text-text-primary">Period</h2>
      <div className="flex flex-wrap gap-2">{flows.map(({ value, label }) => <button key={value} type="button" aria-pressed={draft.flow === value} onClick={() => void saveFlow(value)} className={draft.flow === value ? "rounded-full bg-accent-gold px-3 py-1.5 text-sm text-white" : "rounded-full border border-border-subtle px-3 py-1.5 text-sm"}>{label}</button>)}
        <button type="button" onClick={() => void clear()} className="rounded-full border border-border-subtle px-3 py-1.5 text-sm">No bleeding</button>
      </div>
      <label className="block text-sm text-text-secondary">Note<textarea aria-label="Note" value={draft.note} onChange={(event) => update({ note: event.target.value })} className="mt-1 w-full rounded border border-border-subtle bg-transparent p-2" rows={3} /></label>
      <button type="button" disabled={!draft.flow} onClick={() => draft.flow && void saveFlow(draft.flow)} className="rounded bg-surface-strong px-3 py-1.5 text-sm text-text-primary disabled:opacity-50">Save note</button>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
    </div>
  </section>;
}
