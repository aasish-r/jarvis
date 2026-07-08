import { FocusCoachDashboard } from "../components/FocusCoachDashboard";

export function MentalHealth() {
  return (
    <div className="px-6 py-8 max-w-3xl">
      <header className="border-b border-border-subtle pb-3 mb-6">
        <h1 className="font-serif text-2xl text-text-primary">
          Mental Health
        </h1>
      </header>
      <FocusCoachDashboard />
    </div>
  );
}
