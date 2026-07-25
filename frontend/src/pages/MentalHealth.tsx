import { useSearchParams } from "react-router-dom";
import { FocusCoachDashboard } from "../components/FocusCoachDashboard";
import { HealthIssuesTab } from "../components/HealthIssuesTab";

export function MentalHealth() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "issues" ? "issues" : "focus";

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
      {tab === "focus" ? <FocusCoachDashboard /> : <HealthIssuesTab domain="mental" />}
    </div>
  );
}
