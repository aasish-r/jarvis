import type { PlannerDigitalWellbeing } from "../types/api";

function minutesLabel(minutes: number): string {
  return minutes < 60
    ? `${minutes}m`
    : `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

export function DigitalWellbeingRailCard({
  digitalWellbeing,
}: {
  digitalWellbeing: PlannerDigitalWellbeing;
}) {
  return (
    <section className="rounded-2xl border border-border-subtle bg-bg-card p-4 mb-3">
      <div className="text-[10px] uppercase tracking-wider text-accent-gold mb-1">
        Jarvis
      </div>
      <h3 className="font-serif text-lg text-text-primary">
        Focus today
      </h3>
      <div className="mt-3 grid grid-cols-3 gap-2 text-center">
        <Metric label="Required focus" value={digitalWellbeing.focus_summary.required_focus_minutes == null ? "Not set" : minutesLabel(digitalWellbeing.focus_summary.required_focus_minutes)} />
        <Metric label="Today focus" value={minutesLabel(digitalWellbeing.focus_summary.today_focus_minutes)} />
        <Metric label="Distracted in focus" value={`${minutesLabel(digitalWellbeing.focus_summary.in_block_distraction_minutes)} distracted`} />
      </div>
      <div className="mt-3 border-t border-border-subtle pt-3 space-y-1">
        {digitalWellbeing.focus_summary.blocks.map((block) => (
          <div key={block.id} className="flex justify-between text-[11px] text-text-muted">
            <span>{block.title}</span>
            <span>{block.status === "clean" ? "Clean" : `${minutesLabel(block.distraction_minutes)} distracted`}</span>
          </div>
        ))}
      </div>
    </section>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return <div><div className="text-[10px] uppercase tracking-wider text-text-muted">{label}</div><div className="font-serif text-lg text-text-primary">{value}</div></div>;
}
