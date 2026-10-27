import { MentalFocusDashboard } from "../components/MentalFocusDashboard";
import { useDateParam } from "../hooks/useDateParam";
import { todayLocalIso } from "../lib/dates";

export function MentalHealth() {
  const today = todayLocalIso();
  const [selectedDate, setSelectedDate] = useDateParam("clamp-to-today");
  return (
    <div className="px-6 py-8 max-w-3xl">
      <header className="mb-6 border-b border-border-subtle pb-3">
        <h1 className="font-serif text-2xl text-text-primary">Mental</h1>
      </header>
      <label className="mb-4 flex items-center gap-2 text-sm text-text-muted">
        Day
        <input
          className="rounded-lg border border-border-subtle bg-bg-card px-3 py-2 text-text-primary"
          type="date"
          max={today}
          value={selectedDate}
          onChange={(event) => setSelectedDate(event.currentTarget.value)}
        />
      </label>
      <MentalFocusDashboard date={selectedDate} />
    </div>
  );
}
