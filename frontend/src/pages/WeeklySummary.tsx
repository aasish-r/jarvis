import { useEffect, useState } from "react";
import { getLatest } from "../api/weekly-summary";
import type { WeeklySummary as WeeklySummaryType } from "../types/api";

export function WeeklySummary() {
  const [summary, setSummary] = useState<WeeklySummaryType | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  useEffect(() => {
    getLatest()
      .then(setSummary)
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div>
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-8">
          Your week
        </h1>
        <p className="text-sm italic text-text-dim">Loading…</p>
      </div>
    );
  }

  if (error || !summary) {
    return (
      <div>
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-8">
          Your week
        </h1>
        <p className="text-sm italic text-text-dim">
          No weekly summary available yet. Summaries generate each Sunday.
        </p>
      </div>
    );
  }

  const weekRange = formatWeekRange(summary.week_start);

  return (
    <div className="max-w-[640px] mx-auto">
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-2">
        {weekRange}
      </p>
      <h1 className="font-serif text-[26px] font-normal text-text-primary leading-[1.2] tracking-tight mb-8">
        Your week
      </h1>

      {/* Narrative */}
      <p className="font-serif text-[15px] text-text-secondary leading-[1.7] mb-8">
        {summary.narrative}
      </p>

      {/* Patterns */}
      {summary.patterns.length > 0 && (
        <section className="mb-8">
          <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-3">
            Patterns noticed
          </p>
          <ul className="space-y-2">
            {summary.patterns.map((p, i) => (
              <li
                key={i}
                className="text-sm text-text-secondary leading-relaxed"
              >
                {p.observation}
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* Wins */}
      {summary.wins && summary.wins.length > 0 && (
        <section className="mb-8">
          <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-3">
            Things you did
          </p>
          <ul className="space-y-2">
            {summary.wins.map((w, i) => (
              <li
                key={i}
                className="text-sm text-text-secondary leading-relaxed"
              >
                {w}
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* Browser attention this week */}
      {summary.wellbeing_week &&
        ((summary.wellbeing_week.by_category?.length ?? 0) > 0 ||
          (summary.wellbeing_week.top_distractions?.length ?? 0) > 0) && (
          <section className="mb-8">
            <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-3">
              Browser attention this week
            </p>
            {summary.wellbeing_week.by_category &&
              summary.wellbeing_week.by_category.length > 0 && (
                <ul className="space-y-1 mb-3">
                  {summary.wellbeing_week.by_category.map((c) => (
                    <li
                      key={c.category}
                      className="flex justify-between text-sm text-text-secondary"
                    >
                      <span className="capitalize">{c.category}</span>
                      <span className="tabular-nums text-text-muted">
                        {formatMinutes(c.active_seconds)}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            {summary.wellbeing_week.top_distractions &&
              summary.wellbeing_week.top_distractions.length > 0 && (
                <>
                  <p className="text-[10px] uppercase tracking-[0.1em] text-text-dim mb-2">
                    Top distractions
                  </p>
                  <ul className="space-y-1">
                    {summary.wellbeing_week.top_distractions
                      .slice(0, 3)
                      .map((d) => (
                        <li
                          key={d.domain}
                          className="flex justify-between text-sm text-text-secondary"
                        >
                          <span>{d.domain}</span>
                          <span className="tabular-nums text-text-muted">
                            {formatMinutes(d.active_seconds)}
                          </span>
                        </li>
                      ))}
                  </ul>
                </>
              )}
          </section>
        )}

      {/* Reflection question */}
      <section className="border-t border-border-default pt-6">
        <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-3">
          This week's question
        </p>
        <p className="font-serif text-sm text-text-primary italic leading-relaxed">
          {summary.reflection_question}
        </p>
      </section>
    </div>
  );
}

function formatMinutes(activeSeconds: number): string {
  const minutes = Math.round(activeSeconds / 60);
  if (minutes < 60) return `${minutes}m`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m === 0 ? `${h}h` : `${h}h ${m}m`;
}

function formatWeekRange(weekStart: string): string {
  const start = new Date(weekStart);
  const end = new Date(start);
  end.setDate(end.getDate() + 6);
  const fmt = (d: Date) =>
    d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
  return `${fmt(start)} – ${fmt(end)}`;
}
