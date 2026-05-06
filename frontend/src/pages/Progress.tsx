import { useEffect, useState } from "react";
import { getWidgetData } from "../api/widgets";

interface ConsistencyDay {
  date: string;
  has_log: boolean;
}

export function Progress() {
  const [consistency, setConsistency] = useState<ConsistencyDay[]>([]);
  const [domains, setDomains] = useState<Record<string, unknown>[]>([]);
  const [goalMomentum, setGoalMomentum] = useState<Record<string, unknown>[]>(
    [],
  );
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      getWidgetData("streak").catch(() => ({}) as Record<string, unknown>),
      getWidgetData("body_today").catch(() => ({}) as Record<string, unknown>),
      getWidgetData("momentum").catch(() => ({}) as Record<string, unknown>),
    ])
      .then(([streakRes, bodyRes, momentumRes]) => {
        setConsistency((streakRes["days"] as ConsistencyDay[]) ?? []);
        setDomains((bodyRes["domains"] as Record<string, unknown>[]) ?? []);
        setGoalMomentum(
          (momentumRes["goals"] as Record<string, unknown>[]) ?? [],
        );
      })
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div>
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-8">
          Progress
        </h1>
        <p className="text-sm italic text-text-dim">Loading…</p>
      </div>
    );
  }

  return (
    <div className="max-w-[640px] mx-auto">
      <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-8">
        Progress
      </h1>

      {/* Consistency */}
      <section className="mb-10">
        <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-3">
          This week's consistency
        </p>
        <div className="flex gap-1.5">
          {consistency.length > 0
            ? consistency.map((day) => (
                <div
                  key={day.date}
                  className={`w-8 h-3 rounded-sm ${
                    day.has_log ? "bg-accent-gold" : "bg-accent-gold-pale"
                  }`}
                  title={day.date}
                />
              ))
            : Array.from({ length: 7 }).map((_, i) => (
                <div
                  key={i}
                  className="w-8 h-3 rounded-sm bg-accent-gold-pale"
                />
              ))}
        </div>
      </section>

      {/* By domain */}
      {domains.length > 0 && (
        <section className="mb-10">
          <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-3">
            By domain
          </p>
          <div className="space-y-3">
            {domains.map((d) => (
              <div
                key={d["name"] as string}
                className="flex items-center justify-between"
              >
                <span className="text-xs text-text-secondary capitalize">
                  {d["name"] as string}
                </span>
                <span className="text-[11px] text-text-dim">
                  {d["summary"] as string}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Goal momentum */}
      {goalMomentum.length > 0 && (
        <section>
          <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-3">
            Goal momentum
          </p>
          <div className="space-y-3">
            {goalMomentum.map((g) => (
              <div key={g["name"] as string}>
                <p className="font-serif text-sm text-text-primary">
                  {g["name"] as string}
                </p>
                <p className="text-xs text-text-dim mt-0.5">
                  {g["summary"] as string}
                </p>
              </div>
            ))}
          </div>
        </section>
      )}

      {domains.length === 0 &&
        goalMomentum.length === 0 &&
        consistency.length === 0 && (
          <p className="text-sm text-text-dim italic">
            Not enough data yet. Keep journaling — patterns will appear here.
          </p>
        )}
    </div>
  );
}
