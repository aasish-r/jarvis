import { Link } from "react-router-dom";
import { settingsPath } from "../lib/settingsSections";
import { useMentalFocusOverview } from "../hooks/useMentalFocusDashboard";

const minutesLabel = (minutes: number) => {
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? `${hours}h ${rest}m` : `${hours}h`;
};

export function MentalFocusDashboard({ date }: { date: string }) {
  const query = useMentalFocusOverview(date, 2);
  const data = query.data;

  if (query.isLoading)
    return <p className="text-sm text-text-muted">Loading focus overview...</p>;
  if (query.isError) {
    return (
      <div className="space-y-2">
        <p className="text-sm text-text-muted">
          Unable to load focus overview.
        </p>
        <button
          className="text-sm text-accent-gold"
          onClick={() => void query.refetch()}
          type="button"
        >
          Retry
        </button>
      </div>
    );
  }
  if (!data)
    return <p className="text-sm text-text-muted">No mental focus data yet.</p>;

  const summary = data.focus_summary;
  return (
    <div className="space-y-5">
      <section className="rounded-lg border border-border-subtle bg-bg-card p-4">
        <h2 className="font-serif text-lg text-text-primary">Focus today</h2>
        <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Metric
            label="Required focus"
            value={
              summary.required_focus_minutes == null
                ? "Not set"
                : minutesLabel(summary.required_focus_minutes)
            }
          />
          <Metric
            label="Today focus"
            value={minutesLabel(summary.today_focus_minutes)}
          />
          <Metric
            label="Distracted in focus"
            value={minutesLabel(summary.in_block_distraction_minutes)}
          />
        </div>
        <div className="mt-4 space-y-2">
          {summary.blocks.length === 0 ? (
            <p className="text-sm text-text-muted">
              No planned focus blocks today.
            </p>
          ) : (
            summary.blocks.map((block, index) => (
              <div
                className="flex justify-between border-t border-border-subtle pt-2 text-sm"
                key={`${index}-${block.status}`}
              >
                <span className="text-text-primary">
                  Focus block {index + 1}
                </span>
                <span className="text-text-muted">
                  {block.status === "clean"
                    ? "Clean"
                    : `${minutesLabel(block.distraction_minutes)} distracted`}
                </span>
              </div>
            ))
          )}
        </div>
        <div className="mt-4 border-t border-border-subtle pt-3">
          <div className="flex justify-between text-sm">
            <span>Day-wide distraction</span>
            <span>
              {minutesLabel(data.day_distractions.minutes)} ·{" "}
              {data.day_distractions.opens} opens
            </span>
          </div>
          {data.day_distractions.sources.map((source) => (
            <div
              className="mt-2 flex justify-between text-xs text-text-muted"
              key={source.label}
            >
              <span>{source.label}</span>
              <span>
                {source.opens} opens · {minutesLabel(source.active_minutes)}
              </span>
            </div>
          ))}
          {data.day_distractions.sources.length === 0 && (
            <p className="mt-2 text-sm text-text-muted">
              No passive distraction data for this day.
            </p>
          )}
        </div>
        <div className="mt-4 space-y-2">
          {data.rules.map((rule) => (
            <div className="flex justify-between gap-3 text-sm" key={rule.id}>
              <span>{rule.text}</span>
              <span className="text-text-muted">{rule.detail}</span>
            </div>
          ))}
          <Link
            className="text-xs text-accent-gold"
            to={settingsPath("memory")}
          >
            Manage rules
          </Link>
        </div>
      </section>

      <section className="rounded-lg border border-border-subtle bg-bg-card p-4">
        <h2 className="font-serif text-lg text-text-primary">Progress</h2>
        <div className="mt-3 space-y-3 text-sm text-text-muted">
          <Progress
            label="Focus against target"
            value={summary.today_focus_minutes}
            max={
              summary.required_focus_minutes ??
              Math.max(summary.today_focus_minutes, 1)
            }
          />
          <Progress
            label="Distracted in focus"
            value={summary.in_block_distraction_minutes}
            max={Math.max(summary.today_focus_minutes, 1)}
          />
          <div>
            Follow-through: {data.progress.follow_through.done} done ·{" "}
            {data.progress.follow_through.dropped} dropped
          </div>
          <div>
            Plan vs reality:{" "}
            {minutesLabel(data.progress.plan_vs_reality.focused_min)} /{" "}
            {minutesLabel(data.progress.plan_vs_reality.planned_min)}
          </div>
        </div>
      </section>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-border-subtle p-3">
      <div className="text-xs uppercase tracking-label text-text-muted">
        {label}
      </div>
      <div className="mt-1 font-serif text-xl text-text-primary">{value}</div>
    </div>
  );
}
function Progress({
  label,
  value,
  max,
}: {
  label: string;
  value: number;
  max: number;
}) {
  return (
    <div>
      <div className="flex justify-between">
        <span>{label}</span>
        <span>{minutesLabel(value)}</span>
      </div>
      <div className="mt-1 h-2 rounded-full bg-bg-chip">
        <div
          aria-label={`${label}: ${minutesLabel(value)}`}
          className="h-2 rounded-full bg-accent-gold"
          style={{ width: `${Math.min(100, (value / max) * 100)}%` }}
        />
      </div>
    </div>
  );
}
