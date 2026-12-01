/**
 * Progress Calendar: Interactive calendar with day detail view
 *
 * Click any day to see what happened:
 * - Learning outcomes (evidence of applying lessons)
 * - Habits (the selected goal's repeating tasks and their day state)
 * - Completed tasks
 * - Wins logged
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type {
  CommitmentDayState,
  GoalProgressResponse,
  GoalResponse,
} from "../types/goals";
import type {
  TransformationCalendarResponse,
  ProgressCommitment,
  ProgressDay,
} from "../types/progress";
import {
  listLearningEvidenceByDate,
  type LearningEvidenceWithLearning,
} from "../api/learnings";
import { listCompletedTasksByDate } from "../api/tasks";
import { listGoalProgress } from "../api/goals";
import { queryKeys } from "../lib/queryKeys";
import { Card } from "../ui/Card";
import { Text } from "../ui/Text";
import {
  format,
  startOfWeek,
  addDays,
  isSameMonth,
  isToday,
  parseISO,
} from "date-fns";

/** Emoji indicator for a 1–5 goal-progress sentiment score. */
function sentimentEmoji(sentiment: number): string {
  if (sentiment <= 1) return "😟";
  if (sentiment === 2) return "😕";
  if (sentiment === 3) return "😐";
  if (sentiment === 4) return "🙂";
  return "😄";
}

/**
 * The honest, score-free copy for one commitment on one day. A `missed` day was
 * closed by the system after the grace window; a `skipped` day was the user's
 * own choice, so the two never share a word.
 */
const COMMITMENT_STATE_COPY: Record<CommitmentDayState, string> = {
  done: "done",
  open: "still open",
  not_planned: "not a repeat day",
  missed: "closed quietly after 2 days",
  skipped: "skipped by you",
  planned: "planned",
};

function commitmentStateCopy(
  commitment: ProgressCommitment,
  state: CommitmentDayState,
  selectedDate: string,
): string {
  // A quota names no day: it is kept or it is not, and its period's count says
  // where it stands. It must never borrow the fixed-day copy ("not a repeat
  // day · Mon, Wed, Fri") or invert its ratio when the target is exceeded.
  if (commitment.cadence_kind === "quota") {
    if (state === "done") return COMMITMENT_STATE_COPY.done;
    const planned = commitment.planned_this_week;
    const done = commitment.done_this_week;
    const unit = commitment.period === "month" ? "month" : "week";
    if (planned > 0 && done > planned)
      return `not done · ${done} done this ${unit}`;
    if (planned > 0) return `not done · ${done} of ${planned} this ${unit}`;
    return "not done";
  }
  if (state !== "not_planned") return COMMITMENT_STATE_COPY[state];
  // An off-plan day still points forward to the next planned day in the
  // requested window rather than reading as "not done".
  const next = commitment.states.find(
    (entry) => entry.date > selectedDate && entry.state === "planned",
  );
  const base = `${COMMITMENT_STATE_COPY.not_planned} · ${commitment.cadence}`;
  return next ? `${base} · next ${format(parseISO(next.date), "EEE")}` : base;
}

interface DayCommitment {
  commitment: ProgressCommitment;
  state: CommitmentDayState;
}

interface CommitmentGroup {
  goalId: string;
  name: string;
  entries: DayCommitment[];
}

interface Props {
  goals: GoalResponse[];
  parentGoals: GoalResponse[];
  currentChildren: GoalResponse[];
  effectiveParentId: string | null;
  response?: TransformationCalendarResponse;
  loading: boolean;
  effectiveMonth: string;
  onParentChange: (id: string) => void;
  onChildChange: (id: string) => void;
  onMonthChange: (month: string) => void;
}

export function ProgressCalendar({
  goals,
  parentGoals,
  currentChildren,
  effectiveParentId,
  response,
  loading,
  effectiveMonth,
  onParentChange,
  onChildChange,
  onMonthChange,
}: Props) {
  const [selectedDate, setSelectedDate] = useState<string | null>(
    format(new Date(), "yyyy-MM-dd"),
  );

  // Fetch learning evidence for selected date
  const { data: dayLearnings = [], isLoading: isLoadingLearnings } = useQuery<
    LearningEvidenceWithLearning[]
  >({
    queryKey: queryKeys.learnings.evidenceByDate(selectedDate),
    queryFn: () => listLearningEvidenceByDate(selectedDate!),
    enabled: !!selectedDate,
  });

  // Fetch completed tasks for selected date
  const { data: dayTasks = [], isLoading: isLoadingTasks } = useQuery({
    queryKey: queryKeys.tasks.completedByDate(selectedDate),
    queryFn: () => listCompletedTasksByDate(selectedDate!),
    enabled: !!selectedDate,
  });

  // Fetch goal progress notes for every goal, then keep the selected day's.
  const goalIds = goals.map((goal) => goal.id);
  const { data: dayGoalProgress = [], isLoading: isLoadingProgress } = useQuery<
    GoalProgressResponse[]
  >({
    queryKey: queryKeys.goalProgress(selectedDate, goalIds),
    queryFn: async () => {
      const results = await Promise.all(
        goalIds.map((id) => listGoalProgress(id)),
      );
      return results.flat().filter((entry) => entry.date === selectedDate);
    },
    enabled: !!selectedDate && goalIds.length > 0,
  });

  if (loading) {
    return (
      <div className="max-w-[1200px] mx-auto">
        <h1 className="font-serif text-hero font-normal text-text-primary tracking-tight mb-8">
          Progress
        </h1>
        <p className="text-sm italic text-text-dim">Loading…</p>
      </div>
    );
  }

  if (!response || goals.length === 0) {
    return (
      <div className="max-w-[1200px] mx-auto">
        <h1 className="font-serif text-hero font-normal text-text-primary tracking-tight mb-6">
          Progress
        </h1>
        <Card className="p-6 text-center">
          <Text className="text-text-dim mb-4">
            Create a goal to start tracking your progress.
          </Text>
          <a
            href="/goals?new=true"
            className="inline-block px-4 py-2 bg-accent-gold text-bg-base rounded-lg hover:opacity-90 transition-opacity"
          >
            Create your first goal
          </a>
        </Card>
      </div>
    );
  }

  // Progress days carry per-day wins (plain strings), so look up the
  // selected day rather than using the week-level `weekly_wins`.
  const selectedDay = (response?.days || []).find(
    (d: ProgressDay) => d.date === selectedDate,
  );
  const dayWins = selectedDay?.wins ?? [];

  // Map goal ids to names for labelling goal progress notes.
  const goalNameById = new Map(goals.map((goal) => [goal.id, goal.name]));

  // The selected day's commitments come from the calendar response, so a day
  // click never triggers an extra request.
  const dayCommitments: DayCommitment[] = (response?.commitments ?? []).flatMap(
    (commitment) => {
      const state = commitment.states.find(
        (entry) => entry.date === selectedDate,
      );
      return state ? [{ commitment, state: state.state }] : [];
    },
  );

  // A parent selection carries its children's commitments; group them by goal
  // name so the day reads as sub-goals rather than one merged list. A single
  // goal selection needs no labels.
  const frontNameById = new Map(
    (response?.fronts ?? []).map((front) => [front.id, front.name]),
  );
  const commitmentGroups: CommitmentGroup[] = [];
  for (const entry of dayCommitments) {
    const goalId = entry.commitment.goal_id;
    let group = commitmentGroups.find(
      (candidate) => candidate.goalId === goalId,
    );
    if (!group) {
      group = {
        goalId,
        name:
          frontNameById.get(goalId) ?? goalNameById.get(goalId) ?? "Sub-goal",
        entries: [],
      };
      commitmentGroups.push(group);
    }
    group.entries.push(entry);
  }
  const showCommitmentGroups = commitmentGroups.some(
    (group) => group.goalId !== response?.goal?.id,
  );
  if (showCommitmentGroups) {
    // Keep the selected goal's own commitments first, so the quiet overflow
    // line always counts sub-goals rather than the goal the user picked.
    commitmentGroups.sort((a, b) => {
      if (a.goalId === response?.goal?.id) return -1;
      if (b.goalId === response?.goal?.id) return 1;
      return 0;
    });
  }
  const visibleCommitmentGroups = showCommitmentGroups
    ? commitmentGroups.slice(0, 2)
    : commitmentGroups;
  const hiddenCommitmentGroupCount =
    commitmentGroups.length - visibleCommitmentGroups.length;

  // Build calendar data
  const daysWithActivity = new Set(
    (response?.days || [])
      .filter(
        (d: ProgressDay) =>
          d.wins.length > 0 ||
          d.caption ||
          d.quality.goal_evidence ||
          d.quality.plan_integrity ||
          d.quality.focus_depth,
      )
      .map((d: ProgressDay) => d.date),
  );

  // Generate calendar for the month
  const monthDate = new Date(effectiveMonth + "-01");
  const calendarStart = startOfWeek(monthDate);
  const calendarDays = Array.from({ length: 42 }, (_, i) =>
    addDays(calendarStart, i),
  );

  return (
    <div className="@container max-w-[1200px] mx-auto pb-24">
      {/* Goal selector */}
      <div className="mb-5 flex items-center justify-between gap-3">
        <h1 className="font-serif text-hero font-normal text-text-primary tracking-tight">
          Progress
        </h1>
        <div className="flex items-center gap-4">
          <label className="flex items-center gap-2 text-tiny uppercase tracking-label text-text-dim">
            Goal
            <select
              value={effectiveParentId ?? ""}
              onChange={(e) => onParentChange(e.target.value)}
              className="rounded-full border border-border-default bg-bg-card px-3 py-1 text-xs text-text-secondary"
            >
              {parentGoals.map((goal) => (
                <option key={goal.id} value={goal.id}>
                  {goal.name}
                </option>
              ))}
            </select>
          </label>

          {currentChildren.length > 0 && (
            <label className="flex items-center gap-2 text-tiny uppercase tracking-label text-text-dim">
              Sub-Goal
              <select
                value="all"
                onChange={(e) => onChildChange(e.target.value)}
                className="rounded-full border border-border-default bg-bg-card px-3 py-1 text-xs text-text-secondary"
              >
                <option value="all">All Children</option>
                {currentChildren.map((goal) => (
                  <option key={goal.id} value={goal.id}>
                    {goal.name}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      </div>

      {/* Two-column layout */}
      <div className="grid grid-cols-1 @3xl:grid-cols-2 gap-6">
        {/* Calendar */}
        <Card className="p-6">
          <div className="flex justify-between items-center mb-4">
            <h3 className="font-serif text-lg text-text-primary">
              {format(monthDate, "MMMM yyyy")}
            </h3>
            <div className="flex gap-2">
              <button
                onClick={() => {
                  const prev = new Date(monthDate);
                  prev.setMonth(prev.getMonth() - 1);
                  onMonthChange(format(prev, "yyyy-MM"));
                }}
                className="px-3 py-1 text-sm text-text-dim hover:text-text-primary hover:bg-bg-pale rounded transition-colors"
              >
                ← Prev
              </button>
              <button
                onClick={() => {
                  const next = new Date(monthDate);
                  next.setMonth(next.getMonth() + 1);
                  onMonthChange(format(next, "yyyy-MM"));
                }}
                className="px-3 py-1 text-sm text-text-dim hover:text-text-primary hover:bg-bg-pale rounded transition-colors"
              >
                Next →
              </button>
            </div>
          </div>

          <div className="grid grid-cols-7 gap-1 mb-2">
            {["S", "M", "T", "W", "T", "F", "S"].map((day, idx) => (
              <div key={idx} className="text-center">
                <Text className="text-xs text-text-dim">{day}</Text>
              </div>
            ))}
          </div>

          <div className="grid grid-cols-7 gap-1">
            {calendarDays.map((day, idx) => {
              const dateStr = format(day, "yyyy-MM-dd");
              const inCurrentMonth = isSameMonth(day, monthDate);
              const hasActivity = daysWithActivity.has(dateStr);
              const isTodayDate = isToday(day);
              const isSelected = selectedDate === dateStr;

              if (!inCurrentMonth) {
                return <div key={idx} className="aspect-square" />;
              }

              return (
                <button
                  key={idx}
                  onClick={() => setSelectedDate(dateStr)}
                  className={`
                    aspect-square rounded flex items-center justify-center text-sm relative
                    transition-all
                    ${
                      hasActivity
                        ? "bg-accent-gold text-bg-base font-medium hover:ring-2 hover:ring-accent-gold hover:ring-offset-1"
                        : "bg-bg-pale text-text-dim hover:bg-bg-secondary"
                    }
                    ${isTodayDate ? "ring-2 ring-accent-gold ring-offset-2" : ""}
                    ${isSelected ? "ring-2 ring-text-primary ring-offset-2 z-10" : ""}
                  `}
                  title={hasActivity ? "Click to see details" : "No activity"}
                >
                  {format(day, "d")}
                </button>
              );
            })}
          </div>

          <div className="mt-4 pt-4 border-t border-border-default flex items-center gap-4">
            <div className="flex items-center gap-2">
              <div className="w-4 h-4 rounded bg-accent-gold" />
              <Text className="text-xs text-text-muted">Evidence logged</Text>
            </div>
            <div className="flex items-center gap-2">
              <div className="w-4 h-4 rounded bg-bg-pale" />
              <Text className="text-xs text-text-muted">No activity</Text>
            </div>
          </div>
        </Card>

        {/* Day detail panel */}
        <Card className="p-6">
          <div className="flex justify-between items-center mb-4">
            <h3 className="font-serif text-lg text-text-primary">
              {selectedDate
                ? format(parseISO(selectedDate), "EEEE, MMMM d")
                : "Select a day"}
            </h3>
            {selectedDate && isToday(parseISO(selectedDate)) && (
              <span className="px-2 py-1 bg-bg-pale text-accent-gold text-xs rounded">
                Today
              </span>
            )}
          </div>

          {!selectedDate && (
            <Text className="text-text-muted text-sm">
              Click on a day in the calendar to see what happened
            </Text>
          )}

          {selectedDate && (
            <div className="space-y-6">
              {/* Learning outcomes for the day (hidden when empty) */}
              {(isLoadingLearnings || dayLearnings.length > 0) && (
                <div>
                  <h4 className="font-medium text-text-primary mb-3 flex items-center gap-2">
                    <span className="text-lg">💡</span>
                    Learning outcomes
                  </h4>
                  {isLoadingLearnings ? (
                    <Text className="text-text-dim text-sm italic">
                      Loading...
                    </Text>
                  ) : (
                    <ul className="space-y-2">
                      {dayLearnings.map((evidence) => {
                        const badgeColor = {
                          followed: "bg-bg-pale text-accent-gold",
                          noticed: "bg-bg-pale text-text-secondary",
                          drifted: "bg-bg-pale text-text-muted",
                        }[evidence.polarity];

                        return (
                          <li
                            key={evidence.id}
                            className="flex gap-3 items-start p-3 rounded-lg bg-bg-pale"
                          >
                            <span
                              className={`px-2 py-1 rounded text-xs font-medium ${badgeColor}`}
                            >
                              {evidence.polarity}
                            </span>
                            <div className="flex-1">
                              <Text className="font-medium">
                                {evidence.summary}
                              </Text>
                              {evidence.learning_title && (
                                <Text
                                  as="div"
                                  className="text-xs font-semibold text-text-secondary mt-1"
                                >
                                  {evidence.learning_title}
                                </Text>
                              )}
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </div>
              )}

              {/* Habits for the day (hidden when the goal has none) */}
              {dayCommitments.length > 0 && (
                <div>
                  <h4 className="font-medium text-text-primary mb-3 flex items-center gap-2">
                    <span className="text-lg">↻</span>
                    Habits
                  </h4>
                  <div className="space-y-3">
                    {visibleCommitmentGroups.map((group) => (
                      <div key={group.goalId}>
                        {showCommitmentGroups && (
                          <Text as="div" variant="micro" className="mb-2">
                            {group.name}
                          </Text>
                        )}
                        <ul className="space-y-2">
                          {group.entries.map(({ commitment, state }) => (
                            <li
                              key={commitment.series_id}
                              className="p-3 rounded-lg bg-bg-pale"
                            >
                              <Text className="font-medium">
                                {commitment.title}
                              </Text>
                              <div className="mt-1 text-label text-text-dim">
                                {selectedDate &&
                                  commitmentStateCopy(
                                    commitment,
                                    state,
                                    selectedDate,
                                  )}
                              </div>
                            </li>
                          ))}
                        </ul>
                      </div>
                    ))}
                  </div>
                  {showCommitmentGroups && hiddenCommitmentGroupCount > 0 && (
                    <div className="mt-2 text-label text-text-dim">
                      …and {hiddenCommitmentGroupCount} more sub-goal
                      {hiddenCommitmentGroupCount === 1 ? "" : "s"}
                    </div>
                  )}
                </div>
              )}

              {/* Completed tasks for the day (hidden when empty) */}
              {(isLoadingTasks || dayTasks.length > 0) && (
                <div>
                  <h4 className="font-medium text-text-primary mb-3 flex items-center gap-2">
                    <span className="text-lg">✅</span>
                    Completed tasks
                  </h4>
                  {isLoadingTasks ? (
                    <Text className="text-text-dim text-sm italic">
                      Loading...
                    </Text>
                  ) : (
                    <ul className="space-y-2">
                      {dayTasks.map((task) => (
                        <li
                          key={task.id}
                          className="flex gap-3 items-start p-3 rounded-lg bg-bg-pale"
                        >
                          <span className="text-accent-gold">✓</span>
                          <div className="flex-1">
                            <Text className="font-medium">{task.title}</Text>
                            {task.goal_name && (
                              <Text
                                as="div"
                                className="text-xs text-text-muted mt-1"
                              >
                                Goal:{" "}
                                <span className="font-medium text-accent-gold">
                                  {task.goal_name}
                                </span>
                              </Text>
                            )}
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}

              {/* Goal progress notes for the day (hidden when empty) */}
              {(isLoadingProgress || dayGoalProgress.length > 0) && (
                <div>
                  <h4 className="font-medium text-text-primary mb-3 flex items-center gap-2">
                    <span className="text-lg">📝</span>
                    Goal progress
                  </h4>
                  {isLoadingProgress ? (
                    <Text className="text-text-dim text-sm italic">
                      Loading...
                    </Text>
                  ) : (
                    <ul className="space-y-2">
                      {dayGoalProgress.map((entry) => (
                        <li
                          key={entry.id}
                          className="flex gap-3 items-start p-3 rounded-lg bg-bg-pale"
                        >
                          <span
                            className="text-lg"
                            title={`Feeling ${entry.sentiment} of 5`}
                          >
                            {sentimentEmoji(entry.sentiment)}
                          </span>
                          <div className="flex-1">
                            <Text
                              as="div"
                              className="text-xs text-text-muted mb-1"
                            >
                              {goalNameById.get(entry.goal_id) ?? "Goal"} ·{" "}
                              {format(parseISO(entry.date), "MMM d")}
                            </Text>
                            <Text className="font-medium">{entry.note}</Text>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}

              {/* Wins for the day (hidden when empty) */}
              {dayWins.length > 0 && (
                <div>
                  <h4 className="font-medium text-text-primary mb-3 flex items-center gap-2">
                    <span className="text-lg">🌟</span>
                    Wins
                  </h4>
                  <ul className="space-y-2">
                    {dayWins.map((win, idx) => (
                      <li
                        key={idx}
                        className="flex gap-3 items-start p-3 rounded-lg bg-accent-gold/10 border border-accent-gold/30"
                      >
                        <span className="text-accent-gold">★</span>
                        <Text className="font-medium">{win}</Text>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Focus/recovery evidence: shown when the day has no other
                  loggable content but still carries focus proof, so the
                  sidebar matches the calendar's gold dot. */}
              {!isLoadingLearnings &&
                !isLoadingTasks &&
                !isLoadingProgress &&
                dayLearnings.length === 0 &&
                dayTasks.length === 0 &&
                dayGoalProgress.length === 0 &&
                dayWins.length === 0 &&
                (selectedDay?.quality.goal_evidence ||
                  selectedDay?.quality.plan_integrity ||
                  selectedDay?.quality.focus_depth ||
                  selectedDay?.caption) && (
                  <div>
                    <h4 className="font-medium text-text-primary mb-3 flex items-center gap-2">
                      <span className="text-lg">🎯</span>
                      Focus session
                    </h4>
                    <ul className="space-y-2">
                      <li className="flex gap-3 items-start p-3 rounded-lg bg-bg-pale">
                        <span className="text-accent-gold">✓</span>
                        <div className="flex-1">
                          <Text className="font-medium">
                            {selectedDay?.caption
                              ? `Distraction noted: ${selectedDay.caption}`
                              : "Focused work completed"}
                          </Text>
                          {selectedDay?.challenge &&
                            selectedDay.challenge !== selectedDay.caption && (
                              <Text
                                as="div"
                                className="text-xs text-text-muted mt-1"
                              >
                                Challenge: {selectedDay.challenge}
                              </Text>
                            )}
                        </div>
                      </li>
                    </ul>
                  </div>
                )}

              {/* Empty state */}
              {!isLoadingLearnings &&
                !isLoadingTasks &&
                !isLoadingProgress &&
                dayLearnings.length === 0 &&
                dayTasks.length === 0 &&
                dayGoalProgress.length === 0 &&
                dayWins.length === 0 &&
                dayCommitments.length === 0 &&
                !selectedDay?.quality.goal_evidence &&
                !selectedDay?.quality.plan_integrity &&
                !selectedDay?.quality.focus_depth &&
                !selectedDay?.caption && (
                  <div className="text-center py-8">
                    <Text as="div" className="text-text-muted mb-2">
                      No activity recorded for{" "}
                      {format(parseISO(selectedDate), "MMMM d")}
                    </Text>
                    <Text className="text-sm text-text-dim">
                      This day is available for logging progress
                    </Text>
                  </div>
                )}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
