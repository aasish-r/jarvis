import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { getByWeek, getHistory } from "../api/weekly-summary";
import { WeeklyReflection } from "./WeeklyReflection";

function weekLabel(weekStart: string, weekEnd: string) {
  const format = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric" });
  return `${format.format(new Date(`${weekStart}T00:00:00`))} – ${format.format(new Date(`${weekEnd}T00:00:00`))}`;
}

export function WeeklyReflectionArchive() {
  const [selectedWeek, setSelectedWeek] = useState<string | null>(null);
  const historyQ = useQuery({ queryKey: ["weekly-summary", "history"], queryFn: getHistory });
  const reflectionQ = useQuery({
    queryKey: ["weekly-summary", selectedWeek],
    queryFn: () => getByWeek(selectedWeek!),
    enabled: selectedWeek !== null,
  });
  const history = historyQ.data ?? [];
  const previews = history.slice(0, 2);
  const older = history.slice(2);

  return (
    <section className="mt-8 border-t border-border-default pt-6">
      <h2 className="font-serif text-[18px] text-text-primary">Weekly reflections</h2>
      {previews.length > 0 && (
        <div className="mt-3 space-y-2">
          {previews.map((preview) => (
            <button
              key={preview.week_start}
              type="button"
              onClick={() => setSelectedWeek(preview.week_start)}
              className="block w-full rounded-lg border border-border-default bg-bg-card px-3 py-2 text-left hover:border-text-dim"
            >
              <span className="text-xs text-text-secondary">{weekLabel(preview.week_start, preview.week_end)}</span>
              <span className="mt-1 block text-sm text-text-dim">{preview.narrative_preview}</span>
            </button>
          ))}
        </div>
      )}
      {older.length > 0 && (
        <label className="mt-3 block text-xs text-text-dim">
          Older weekly reflection
          <select
            aria-label="Older weekly reflection"
            value={selectedWeek && older.some((week) => week.week_start === selectedWeek) ? selectedWeek : ""}
            onChange={(event) => setSelectedWeek(event.target.value || null)}
            className="ml-2 rounded border border-border-default bg-bg-card px-2 py-1 text-text-secondary"
          >
            <option value="">Select a week</option>
            {older.map((week) => <option key={week.week_start} value={week.week_start}>{weekLabel(week.week_start, week.week_end)}</option>)}
          </select>
        </label>
      )}
      {reflectionQ.data && <WeeklyReflection reflection={reflectionQ.data} />}
    </section>
  );
}
