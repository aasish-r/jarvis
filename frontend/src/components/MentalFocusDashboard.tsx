import { useState } from "react";
import { Link } from "react-router-dom";
import { settingsPath } from "../lib/settingsSections";
import {
  useCreateMentalFocusHabit,
  useDeleteMentalFocusHabit,
  useMentalFocusOverview,
  usePatchMentalFocusHabit,
  useToggleMentalFocusHabit,
} from "../hooks/useMentalFocusDashboard";

const minutesLabel = (minutes: number) => {
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? `${hours}h ${rest}m` : `${hours}h`;
};

export function MentalFocusDashboard({ date }: { date: string }) {
  const query = useMentalFocusOverview(date, 2);
  const data = query.data;
  const toggle = useToggleMentalFocusHabit(date);
  const create = useCreateMentalFocusHabit(date);
  const patch = usePatchMentalFocusHabit(date);
  const remove = useDeleteMentalFocusHabit(date);
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState("");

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
        <div className="mt-4 border-t border-border-subtle pt-3">
          <div className="flex items-center justify-between">
            <h3 className="font-medium">Focus habits</h3>
            <button
              className="text-xs text-accent-gold"
              onClick={() => setEditing((value) => !value)}
              type="button"
            >
              Manage
            </button>
          </div>
          <div className="mt-2 flex flex-wrap gap-2">
            {data.habits.map((habit) => (
              <label
                className="flex items-center gap-2 rounded-full border border-border-subtle px-3 py-2 text-sm"
                key={habit.id}
              >
                <input
                  checked={habit.done}
                  onChange={(event) =>
                    toggle.mutate({
                      id: habit.id,
                      done: event.currentTarget.checked,
                    })
                  }
                  type="checkbox"
                />
                {habit.title}
              </label>
            ))}
          </div>
          {editing && (
            <div className="mt-3 flex gap-2">
              <input
                className="min-w-0 flex-1 rounded-lg border border-border-subtle px-3 py-2 text-sm"
                onChange={(event) => setTitle(event.target.value)}
                placeholder="Habit title"
                value={title}
              />
              <button
                className="rounded-lg bg-accent-gold px-3 py-2 text-sm"
                onClick={() => {
                  if (title.trim()) create.mutate({ title: title.trim() });
                  setTitle("");
                }}
                type="button"
              >
                Add
              </button>
              {data.habits.map((habit) => (
                <button
                  className="text-xs text-text-muted"
                  key={`delete-${habit.id}`}
                  onClick={() => {
                    patch.mutate({ id: habit.id, body: { active: false } });
                    remove.mutate(habit.id);
                  }}
                  type="button"
                >
                  Hide {habit.title}
                </button>
              ))}
            </div>
          )}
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
            {data.progress.follow_through.missed} missed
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
