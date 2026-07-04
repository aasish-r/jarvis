import { useState } from "react";
import { useFocusCoach } from "../hooks/useFocusCoach";

function minutesLabel(minutes: number): string {
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  const remainder = minutes % 60;
  return remainder ? `${hours}h ${remainder}m` : `${hours}h`;
}

function percentLabel(rate: number): string {
  return `${Math.round(rate * 100)}%`;
}

export function FocusCoachDashboard({ weeks = 2 }: { weeks?: number }) {
  const { data, isLoading } = useFocusCoach(weeks);
  const [showToday, setShowToday] = useState(false);

  if (isLoading) {
    return <p className="text-sm text-text-muted">Loading focus coach...</p>;
  }

  if (!data) {
    return <p className="text-sm text-text-muted">No focus coach data yet.</p>;
  }

  return (
    <div className="space-y-5">
      <section className="rounded-2xl border border-border-subtle bg-bg-card p-4">
        <div className="flex items-center justify-between gap-3">
          <h2 className="font-serif text-lg text-text-primary">Coach</h2>
          <span className="text-xs uppercase tracking-[0.18em] text-text-muted">
            {weeks} week view
          </span>
        </div>
        <div className="mt-3 space-y-3">
          {data.suggestions.length === 0 ? (
            <p className="text-sm text-text-muted">No suggestions yet.</p>
          ) : (
            data.suggestions.map((suggestion) => (
              <article
                key={suggestion.kind}
                className="rounded-xl border border-border-subtle bg-[#fbf8ef] p-3"
              >
                <div className="font-medium text-text-primary">
                  {suggestion.headline}
                </div>
                <p className="mt-1 text-sm text-text-muted">
                  {suggestion.body}
                </p>
                <p className="mt-2 text-xs text-text-muted">
                  {suggestion.evidence}
                </p>
              </article>
            ))
          )}
        </div>
      </section>

      <section className="rounded-2xl border border-border-subtle bg-bg-card p-4">
        <div className="flex items-center justify-between gap-3">
          <h2 className="font-serif text-lg text-text-primary">Trend</h2>
          <div className="text-sm text-text-muted">
            {data.trend.follow_through.done} done ·{" "}
            {data.trend.follow_through.missed} missed ·{" "}
            {percentLabel(data.trend.follow_through.rate)}
          </div>
        </div>
        <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
          {data.trend.days.map((day) => {
            const height = Math.max(
              12,
              Math.round((day.focused_min / Math.max(day.planned_min, 1)) * 64),
            );
            return (
              <div
                key={day.day}
                data-testid={`trend-day-${day.day}`}
                className={`rounded-xl border border-border-subtle p-2 ${
                  day.below_baseline
                    ? "below-baseline bg-[#fff1eb]"
                    : "bg-[#f7f5ef]"
                }`}
              >
                <div className="text-[11px] text-text-muted">
                  {day.day.slice(5)}
                </div>
                <div className="mt-2 flex h-16 items-end">
                  <div
                    className="w-full rounded-md bg-accent-gold/70"
                    style={{ height }}
                  />
                </div>
                <div className="mt-2 text-xs text-text-primary">
                  {minutesLabel(day.focused_min)} focused
                </div>
              </div>
            );
          })}
        </div>
        <div className="mt-4 flex flex-wrap gap-4 text-sm text-text-muted">
          <span>
            Planned vs reality:{" "}
            {minutesLabel(data.trend.plan_vs_reality.focused_min)} /{" "}
            {minutesLabel(data.trend.plan_vs_reality.planned_min)}
          </span>
          {data.trend.top_ruptures[0] ? (
            <span>
              Top rupture: {data.trend.top_ruptures[0].label} (
              {data.trend.top_ruptures[0].opens} opens)
            </span>
          ) : null}
        </div>
        {data.trend.plan_vs_reality.note ? (
          <p className="mt-2 text-xs text-text-muted">
            {data.trend.plan_vs_reality.note}
          </p>
        ) : null}
      </section>

      <section className="rounded-2xl border border-border-subtle bg-bg-card p-4">
        <div className="flex items-center justify-between gap-3">
          <h2 className="font-serif text-lg text-text-primary">
            Today drill-in
          </h2>
          <button
            type="button"
            className="text-sm text-accent-gold"
            onClick={() => setShowToday((value) => !value)}
          >
            Today
          </button>
        </div>
        {showToday ? (
          <div className="mt-3 space-y-3">
            {data.today.sessions.length === 0 ? (
              <p className="text-sm text-text-muted">No sessions yet.</p>
            ) : (
              data.today.sessions.map((session) => (
                <article
                  key={session.block_id}
                  className="rounded-xl border border-border-subtle p-3"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <div className="font-medium text-text-primary">
                        {session.title}
                      </div>
                      <div className="text-sm text-text-muted">
                        {session.start} - {session.end}
                      </div>
                    </div>
                    <span className="text-xs uppercase tracking-wide text-text-muted">
                      {session.status ?? "planned"}
                    </span>
                  </div>
                  {session.feedback ? (
                    <div className="mt-2 text-sm text-text-muted">
                      {session.feedback.focus_rating !== null &&
                      session.feedback.work_rating !== null ? (
                        <>
                          Focus {session.feedback.focus_rating}/5 · Work{" "}
                          {session.feedback.work_rating}/5
                        </>
                      ) : session.feedback.missed_reason ? (
                        <>
                          Missed:{" "}
                          {session.feedback.missed_reason.replaceAll("_", " ")}
                        </>
                      ) : (
                        "Feedback saved."
                      )}
                      {session.feedback.note ? (
                        <p className="mt-1 text-text-primary">
                          {session.feedback.note}
                        </p>
                      ) : null}
                    </div>
                  ) : null}
                </article>
              ))
            )}
          </div>
        ) : null}
      </section>
    </div>
  );
}
