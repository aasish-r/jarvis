import { useState } from "react";
import {
  useCreateMentalFocusHabit,
  useDeleteMentalFocusHabit,
  useMentalFocusDashboard,
  usePatchMentalFocusHabit,
  useToggleMentalFocusHabit,
} from "../hooks/useMentalFocusDashboard";

function minutesLabel(minutes: number): string {
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  const remainder = minutes % 60;
  return remainder ? `${hours}h ${remainder}m` : `${hours}h`;
}

function parseKeywords(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

export function MentalFocusDashboard({
  date,
  showTodayDrillIn = true,
}: {
  date: string;
  showTodayDrillIn?: boolean;
}) {
  const { data, isLoading } = useMentalFocusDashboard(date);
  const toggleHabit = useToggleMentalFocusHabit(date);
  const createHabit = useCreateMentalFocusHabit(date);
  const patchHabit = usePatchMentalFocusHabit(date);
  const deleteHabit = useDeleteMentalFocusHabit(date);
  const [editing, setEditing] = useState(false);
  const [showToday, setShowToday] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newKeywords, setNewKeywords] = useState("");

  if (isLoading) {
    return (
      <p className="text-sm text-text-muted">Loading focus dashboard...</p>
    );
  }

  if (!data) {
    return <p className="text-sm text-text-muted">No mental focus data yet.</p>;
  }

  const stats: [string, string, string?][] = [
    [
      "Focus time",
      minutesLabel(data.stats.actual_focus_minutes),
      data.stats.planned_focus_minutes > 0
        ? `${minutesLabel(data.stats.actual_focus_minutes)} / ${minutesLabel(data.stats.planned_focus_minutes)}`
        : undefined,
    ],
    [
      "Quality",
      data.stats.quality_score != null
        ? data.stats.quality_score.toFixed(1)
        : "-",
    ],
    ["Distractions", String(data.stats.distraction_opens)],
    ["Slipped", minutesLabel(data.stats.slipped_minutes)],
  ];

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {stats.map(([label, value, secondary]) => (
          <div
            key={label}
            className="rounded-2xl border border-border-subtle bg-bg-card p-4 shadow-[0_1px_0_rgba(0,0,0,0.04)]"
          >
            <div className="text-xs uppercase tracking-[0.18em] text-text-muted">
              {label}
            </div>
            <div className="mt-2 font-serif text-2xl text-text-primary">
              {value}
            </div>
            {secondary && (
              <div className="mt-1 text-xs text-text-muted">{secondary}</div>
            )}
          </div>
        ))}
      </div>

      <section className="rounded-2xl border border-border-subtle bg-bg-card p-4">
        <div className="flex items-center justify-between gap-3">
          <h2 className="font-serif text-lg text-text-primary">
            Focus Blocks vs Distractions
          </h2>
        </div>
        <div className="mt-3 space-y-3">
          {data.blocks.length === 0 ? (
            <p className="text-sm text-text-muted">
              No planned focus blocks today.
            </p>
          ) : (
            data.blocks.map((block) => (
              <div
                key={block.id}
                className="border-t border-border-subtle pt-3 first:border-t-0 first:pt-0"
              >
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="text-sm text-text-muted">
                      {block.start_time} - {block.end_time}
                    </div>
                    <div className="font-medium text-text-primary">
                      {block.title}
                    </div>
                  </div>
                  <div className="text-sm text-accent-gold">
                    {minutesLabel(block.focused_minutes)} focused
                  </div>
                </div>
                <div className="mt-1 text-sm text-text-muted">
                  {block.top_distraction
                    ? `${block.top_distraction} opened ${block.opens}x · ${minutesLabel(block.slipped_minutes)} slipped`
                    : "clean block"}
                </div>
              </div>
            ))
          )}
        </div>
      </section>

      <section className="rounded-2xl border border-border-subtle bg-bg-card p-4">
        <h2 className="font-serif text-lg text-text-primary">
          Where time slipped
        </h2>
        <div className="mt-3 space-y-2">
          {data.top_distractions.length === 0 ? (
            <p className="text-sm text-text-muted">
              No passive distraction data yet.
            </p>
          ) : (
            data.top_distractions.map((item) => (
              <div
                key={item.label}
                className="grid grid-cols-[1fr_auto] gap-3 text-sm"
              >
                <div className="text-text-primary">{item.label}</div>
                <div className="text-text-muted">
                  {item.opens} opens · {minutesLabel(item.active_minutes)}{" "}
                  active
                </div>
                <div className="col-span-2 text-xs text-text-muted">
                  {item.context}
                </div>
              </div>
            ))
          )}
        </div>
      </section>

      <section className="rounded-2xl border border-border-subtle bg-bg-card p-4">
        <div className="flex items-center justify-between gap-3">
          <h2 className="font-serif text-lg text-text-primary">
            Improve focus
          </h2>
          <button
            className="text-sm text-accent-gold"
            onClick={() => setEditing((value) => !value)}
            type="button"
          >
            Manage
          </button>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          {data.habits.map((habit) => (
            <label
              key={habit.id}
              className="flex items-center gap-2 rounded-full border border-border-subtle px-3 py-2 text-sm text-text-primary"
            >
              <input
                checked={habit.done}
                onChange={(event) =>
                  toggleHabit.mutate({
                    id: habit.id,
                    done: event.currentTarget.checked,
                  })
                }
                type="checkbox"
              />
              <span>{habit.title}</span>
              {habit.source === "journal" && (
                <span
                  className="text-xs text-text-muted"
                  title={habit.evidence ?? undefined}
                >
                  from journal
                </span>
              )}
            </label>
          ))}
        </div>

        {editing && (
          <div className="mt-3 space-y-3 rounded-xl border border-border-subtle p-3">
            <form
              className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]"
              onSubmit={(event) => {
                event.preventDefault();
                const title = newTitle.trim();
                if (!title) return;
                createHabit.mutate({
                  title,
                  match_keywords: parseKeywords(newKeywords),
                  active: true,
                });
                setNewTitle("");
                setNewKeywords("");
              }}
            >
              <input
                className="rounded-lg border border-border-subtle bg-bg-card px-3 py-2 text-sm text-text-primary"
                onChange={(event) => setNewTitle(event.target.value)}
                placeholder="Habit title"
                value={newTitle}
              />
              <input
                className="rounded-lg border border-border-subtle bg-bg-card px-3 py-2 text-sm text-text-primary"
                onChange={(event) => setNewKeywords(event.target.value)}
                placeholder="Keywords, comma-separated"
                value={newKeywords}
              />
              <button
                className="rounded-lg bg-accent-gold px-3 py-2 text-sm text-bg-card"
                type="submit"
              >
                Add
              </button>
            </form>

            <div className="space-y-2">
              {data.habits.map((habit) => (
                <div
                  key={habit.id}
                  className="flex items-center justify-between gap-3 text-sm"
                >
                  <span className="text-text-primary">{habit.title}</span>
                  <div className="flex gap-2">
                    <button
                      className="text-text-muted"
                      onClick={() =>
                        patchHabit.mutate({
                          id: habit.id,
                          body: { active: false },
                        })
                      }
                      type="button"
                    >
                      Hide
                    </button>
                    <button
                      className="text-text-muted"
                      onClick={() => deleteHabit.mutate(habit.id)}
                      type="button"
                    >
                      Delete
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      {showTodayDrillIn ? (
        <section className="rounded-2xl border border-border-subtle bg-bg-card p-4">
          <div className="flex items-center justify-between gap-3">
            <h2 className="font-serif text-lg text-text-primary">
              Today drill-in
            </h2>
            <button
              type="button"
              className="text-sm text-accent-gold"
              onClick={() => setShowToday((value) => !value)}
            >
              Today
            </button>
          </div>
          {showToday ? (
            <div className="mt-3 space-y-3">
              {data.today.sessions.length === 0 ? (
                <p className="text-sm text-text-muted">No sessions yet.</p>
              ) : (
                data.today.sessions.map((session) => (
                  <article
                    key={session.block_id}
                    className="rounded-xl border border-border-subtle p-3"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <div className="font-medium text-text-primary">
                          {session.title}
                        </div>
                        <div className="text-sm text-text-muted">
                          {session.start} - {session.end}
                        </div>
                      </div>
                      <span className="text-xs uppercase tracking-wide text-text-muted">
                        {session.status ?? "planned"}
                      </span>
                    </div>
                    {session.feedback ? (
                      <div className="mt-2 text-sm text-text-muted">
                        {session.feedback.focus_rating !== null &&
                        session.feedback.work_rating !== null ? (
                          <>
                            Focus {session.feedback.focus_rating}/5 · Work{" "}
                            {session.feedback.work_rating}/5
                          </>
                        ) : session.feedback.missed_reason ? (
                          <>
                            Missed:{" "}
                            {session.feedback.missed_reason.replaceAll("_", " ")}
                          </>
                        ) : (
                          "Feedback saved."
                        )}
                        {session.feedback.note ? (
                          <p className="mt-1 text-text-primary">
                            {session.feedback.note}
                          </p>
                        ) : null}
                      </div>
                    ) : null}
                  </article>
                ))
              )}
            </div>
          ) : null}
        </section>
      ) : null}
    </div>
  );
}
