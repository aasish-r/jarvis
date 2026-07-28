import { useState } from "react";
import { usePeriod } from "../hooks/usePeriod";
import { formatLocalDate, todayLocalIso } from "../lib/dates";
import type { BleedDay, PeriodFlow } from "../types/health";

const flows: { value: PeriodFlow; label: string }[] = [
  { value: "spotting", label: "Spotting" }, { value: "light", label: "Light" },
  { value: "medium", label: "Medium" }, { value: "heavy", label: "Heavy" },
];
const flowColor: Record<PeriodFlow, string> = { spotting: "bg-accent-red/20", light: "bg-accent-red/40", medium: "bg-accent-red/65 text-white", heavy: "bg-accent-red text-white" };
type Draft = { flow?: PeriodFlow; note: string };

function datesInMonth(month: Date) {
  const end = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  return Array.from({ length: end }, (_, index) => new Date(month.getFullYear(), month.getMonth(), index + 1));
}

function dateLabel(date: Date, day?: BleedDay) {
  return `${date.toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" })}${day ? `, ${day.flow}${day.note ? ", note" : ""}` : ""}`;
}

export function PeriodTab() {
  const [month, setMonth] = useState(() => new Date(`${todayLocalIso()}T12:00:00`));
  const [selectedDate, setSelectedDate] = useState<string>();
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [error, setError] = useState("");
  const { days, save, remove } = usePeriod(month);
  const saved = days.find((day) => day.date === selectedDate);
  const draft = selectedDate ? (drafts[selectedDate] ?? (saved ? { flow: saved.flow, note: saved.note ?? "" } : { note: "" })) : { note: "" };
  const byDate = new Map(days.map((day) => [day.date, day]));
  const today = todayLocalIso();
  const firstWeekday = new Date(month.getFullYear(), month.getMonth(), 1).getDay();
  const now = new Date(`${today}T12:00:00`);
  const isCurrentMonth = month.getFullYear() === now.getFullYear() && month.getMonth() === now.getMonth();

  function update(next: Partial<Draft>) {
    if (selectedDate) setDrafts((current) => ({ ...current, [selectedDate]: { ...draft, ...next } }));
  }

  async function saveFlow(flow: PeriodFlow, note = draft.note) {
    if (!selectedDate) return;
    update({ flow, note });
    setError("");
    try { await save.mutateAsync({ date: selectedDate, payload: { date: selectedDate, flow, note: note || null } }); }
    catch { setError("Could not save. Try again."); }
  }

  async function clear() {
    if (!selectedDate) return;
    setError("");
    try { await remove.mutateAsync(selectedDate); update({ flow: undefined, note: "" }); }
    catch { setError("Could not save. Try again."); }
  }

  function changeMonth(offset: number) {
    setMonth(new Date(month.getFullYear(), month.getMonth() + offset, 1));
    setSelectedDate(undefined);
    setError("");
  }

  return <section className="max-w-2xl space-y-4">
    <div className="rounded-md border border-border-subtle bg-bg-card p-4">
      <div className="mb-3 flex items-center justify-between"><button type="button" aria-label="Previous month" onClick={() => changeMonth(-1)}>←</button><h2 className="font-serif text-xl text-text-primary">{month.toLocaleDateString("en-US", { month: "long", year: "numeric" })}</h2><button type="button" aria-label="Next month" disabled={isCurrentMonth} onClick={() => changeMonth(1)}>→</button></div>
      <div className="grid grid-cols-7 gap-1 text-center text-xs text-text-muted">{"SMTWTFS".split("").map((day, index) => <span key={`${day}-${index}`}>{day}</span>)}</div>
      <div role="grid" aria-label="Period calendar" className="mt-1 grid grid-cols-7 gap-1">{Array.from({ length: firstWeekday }, (_, index) => <span key={`empty-${index}`} />)}{datesInMonth(month).map((date) => {
        const iso = formatLocalDate(date);
        const day = byDate.get(iso);
        const future = iso > today;
        return <button key={iso} type="button" disabled={future} aria-pressed={selectedDate === iso} aria-label={dateLabel(date, day)} onClick={() => { setSelectedDate(iso); setError(""); }} className={`relative aspect-square rounded-md text-sm ${day ? flowColor[day.flow] : "hover:bg-bg-chip"} ${selectedDate === iso ? "ring-2 ring-accent-gold" : ""} ${future ? "cursor-not-allowed text-text-disabled" : ""}`}>{date.getDate()}{day?.note && <span aria-hidden className="absolute bottom-1 left-1/2 size-1 -translate-x-1/2 rounded-full bg-text-primary" />}</button>;
      })}</div>
    </div>
    {selectedDate && <div className="rounded-md border border-border-subtle bg-bg-card p-4 shadow-floating space-y-3">
      <h3 className="font-serif text-lg text-text-primary">{new Date(`${selectedDate}T12:00:00`).toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" })}</h3>
      <div className="flex flex-wrap gap-2">{flows.map(({ value, label }) => <button key={value} type="button" aria-pressed={draft.flow === value} onClick={() => void saveFlow(value)} className={draft.flow === value ? "rounded-full bg-accent-gold px-3 py-1.5 text-sm text-white" : "rounded-full border border-border-subtle px-3 py-1.5 text-sm"}>{label}</button>)}<button type="button" onClick={() => void clear()} className="rounded-full border border-border-subtle px-3 py-1.5 text-sm">No bleeding</button></div>
      <label className="block text-sm text-text-secondary">Note<textarea aria-label="Note" value={draft.note} onChange={(event) => update({ note: event.target.value })} className="mt-1 w-full rounded border border-border-subtle bg-transparent p-2" rows={3} /></label>
      <button type="button" disabled={!draft.flow} onClick={() => draft.flow && void saveFlow(draft.flow)} className="rounded bg-surface-strong px-3 py-1.5 text-sm text-text-primary disabled:opacity-50">Save note</button>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
    </div>}
  </section>;
}
