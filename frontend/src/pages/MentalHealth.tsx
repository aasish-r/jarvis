import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { getMentalLogs } from "../api/mental";
import { MentalFocusDashboard } from "../components/MentalFocusDashboard";
import { todayLocalIso } from "../lib/dates";
import { ViewComponentHost, WorkspaceView } from "../viewComponents";

export function MentalHealth() {
  const [params, setParams] = useSearchParams();
  const today = todayLocalIso();
  const requestedDate = params.get("date") ?? today;
  const selectedDate = requestedDate <= today && /^\d{4}-\d{2}-\d{2}$/.test(requestedDate) ? requestedDate : today;
  const moodQuery = useQuery({
    queryKey: ["mental", "logs"],
    queryFn: getMentalLogs,
    staleTime: 30_000,
  });

  return (
    <div className="px-6 py-8 max-w-3xl">
      <header className="mb-6 border-b border-border-subtle pb-3">
        <h1 className="font-serif text-2xl text-text-primary">Mental</h1>
      </header>
      <section className="mb-6" aria-label="Mood">
        <WorkspaceView onAction={() => void moodQuery.refetch()}>
          <ViewComponentHost
            componentId="mental.mood"
            payload={{ logs: moodQuery.data ?? [] }}
          />
        </WorkspaceView>
      </section>
      <label className="mb-4 flex items-center gap-2 text-sm text-text-muted">
        Day
        <input className="rounded-lg border border-border-subtle bg-bg-card px-3 py-2 text-text-primary" type="date" max={today} value={selectedDate} onChange={(event) => { const next = new URLSearchParams(params); if (event.currentTarget.value === today) next.delete("date"); else next.set("date", event.currentTarget.value); setParams(next, { replace: false }); }} />
      </label>
      <MentalFocusDashboard date={selectedDate} />
    </div>
  );
}
