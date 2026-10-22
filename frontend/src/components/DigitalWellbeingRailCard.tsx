import type { PlannerDigitalWellbeing } from "../types/planner";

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
    <section className="rounded-lg border border-border-subtle bg-bg-card p-4 mb-3">
      <div className="text-tiny uppercase tracking-wider text-accent-gold mb-1">
        Jarvis
      </div>
      <h3 className="font-serif text-lg text-text-primary">Focus today</h3>
      <div className="mt-3 grid grid-cols-3 gap-2 text-center">
        <Metric
          label="Required focus"
          value={
            digitalWellbeing.focus_summary.required_focus_minutes == null
              ? "Not set"
              : minutesLabel(
                  digitalWellbeing.focus_summary.required_focus_minutes,
                )
          }
        />
        <Metric
          label="Today focus"
          value={minutesLabel(
            digitalWellbeing.focus_summary.today_focus_minutes,
          )}
        />
        <Metric
          label="Distracted in focus"
          value={minutesLabel(
            digitalWellbeing.focus_summary.in_block_distraction_minutes,
          )}
          detail={`${digitalWellbeing.focus_summary.in_block_distraction_opens ?? 0} distractions`}
        />
      </div>
    </section>
  );
}

function Metric({
  label,
  value,
  detail,
}: {
  label: string;
  value: string;
  detail?: string;
}) {
  return (
    <div className="min-w-0">
      <div className="text-tiny uppercase tracking-wider text-text-muted">
        {label}
      </div>
      <div className="font-serif text-lg text-text-primary">{value}</div>
      {detail && <div className="text-tiny text-text-muted">{detail}</div>}
    </div>
  );
}
