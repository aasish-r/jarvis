import { useSearchParams } from "react-router-dom";
import { MentalFocusDashboard } from "../components/MentalFocusDashboard";
import { HealthIssuesTab } from "../components/HealthIssuesTab";
import { todayLocalIso } from "../lib/dates";

export function MentalHealth() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "issues" ? "issues" : "focus";
  const today = todayLocalIso();
  const requestedDate = params.get("date") ?? today;
  const selectedDate = requestedDate <= today && /^\d{4}-\d{2}-\d{2}$/.test(requestedDate) ? requestedDate : today;

  return (
    <div className="px-6 py-8 max-w-3xl">
      <header className="mb-6 border-b border-border-subtle pb-3">
        <div className="flex items-center justify-between gap-4">
          <h1 className="font-serif text-2xl text-text-primary">
            Mental Health
          </h1>
          <div className="inline-flex rounded-full border border-border-subtle bg-bg-card p-1 text-sm">
            {(["focus", "issues"] as const).map((key) => (
              <button
                key={key}
                aria-pressed={tab === key}
                className={
                  tab === key
                    ? "rounded-full bg-surface-strong px-3 py-1.5 text-text-primary"
                    : "rounded-full px-3 py-1.5 text-text-muted"
                }
                onClick={() => {
                  const next = new URLSearchParams(params);
                  if (key === "focus") next.delete("tab");
                  else next.set("tab", key);
                  setParams(next, { replace: false });
                }}
                type="button"
              >
                {key === "focus" ? "Focus" : "Issues"}
              </button>
            ))}
          </div>
        </div>
      </header>
      {tab === "focus" ? (
        <>
          <label className="mb-4 flex items-center gap-2 text-sm text-text-muted">
            Day
            <input className="rounded-lg border border-border-subtle bg-bg-card px-3 py-2 text-text-primary" type="date" max={today} value={selectedDate} onChange={(event) => { const next = new URLSearchParams(params); if (event.currentTarget.value === today) next.delete("date"); else next.set("date", event.currentTarget.value); setParams(next, { replace: false }); }} />
          </label>
          <MentalFocusDashboard date={selectedDate} />
        </>
      ) : <HealthIssuesTab domain="mental" />}
    </div>
  );
}
