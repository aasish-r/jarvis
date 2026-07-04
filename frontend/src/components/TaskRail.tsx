import { useMemo } from "react";
import { Link } from "react-router-dom";
import {
  SortableContext,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import type { GuidelineProgress, PlannerTaskSummary, Task } from "../types/api";
import { DraggableTaskChip } from "./DraggableTaskChip";
import { TimeBudgetBar } from "./TimeBudgetBar";
import { UrgencySection } from "./UrgencySection";

interface Props {
  unscheduledTasks: PlannerTaskSummary[];
  guidelines: GuidelineProgress[];
  selectedDate: string;
}

/** Map PlannerTaskSummary to Task-compatible shape for DraggableTaskChip */
function toChipTask(task: PlannerTaskSummary): Task {
  return {
    id: task.id,
    user_id: "",
    title: task.title,
    description: null,
    priority: task.priority,
    status: "confirmed",
    due_date: task.due_date,
    goal_id: task.goal_id,
    source_id: null,
    ai_reasoning: null,
    estimated_minutes: task.estimated_minutes,
    effort_level: null,
    effort_category: task.effort_category,
    life_area: task.life_area ?? "personal",
    scheduled_date: null,
    scheduled_time: null,
    completed_at: task.completed_at,
    deferred_count: 0,
    comment_count: 0,
    sort_rank: 1000,
    created_at: "",
    updated_at: "",
  };
}

function daysDiff(dateA: string, dateB: string): number {
  const a = new Date(dateA + "T00:00:00");
  const b = new Date(dateB + "T00:00:00");
  return Math.floor((b.getTime() - a.getTime()) / (1000 * 60 * 60 * 24));
}

export function TaskRail({
  unscheduledTasks,
  guidelines,
  selectedDate,
}: Props) {
  const timeBudgetGuideline = useMemo(() => {
    return guidelines.find(
      (g) => g.kind === "time_budget" && g.dow_applies_today && g.time_budget,
    );
  }, [guidelines]);

  const { overdue, today, upcoming } = useMemo(() => {
    const o: PlannerTaskSummary[] = [];
    const t: PlannerTaskSummary[] = [];
    const u: PlannerTaskSummary[] = [];

    for (const task of unscheduledTasks) {
      if (task.due_date && task.due_date < selectedDate) {
        o.push(task);
      } else if (task.due_date === selectedDate) {
        t.push(task);
      } else {
        u.push(task);
      }
    }

    // Sort each tier by priority ASC
    const byPriority = (a: PlannerTaskSummary, b: PlannerTaskSummary) =>
      a.priority - b.priority;
    o.sort(byPriority);
    t.sort(byPriority);
    u.sort(byPriority);

    return { overdue: o, today: t, upcoming: u };
  }, [unscheduledTasks, selectedDate]);

  const sumMinutes = (tasks: PlannerTaskSummary[]) =>
    tasks.reduce((acc, t) => acc + (t.estimated_minutes ?? 0), 0);

  if (unscheduledTasks.length === 0) {
    return (
      <div className="w-[240px] shrink-0 border-r border-border-subtle bg-bg-rail flex flex-col h-full">
        <div className="flex-1 flex items-center justify-center px-4">
          <div className="text-center">
            <p className="text-[11px] text-text-dim italic mb-2">
              No tasks yet. Add some tasks and they&apos;ll appear here for
              scheduling.
            </p>
            <Link
              to="/tasks"
              className="text-[11px] text-accent-gold hover:underline"
            >
              + Add a task
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="w-[240px] shrink-0 border-r border-border-subtle bg-bg-rail flex flex-col h-full">
      {/* Time budget bar */}
      {timeBudgetGuideline?.time_budget && (
        <TimeBudgetBar
          category={timeBudgetGuideline.time_budget.category}
          currentMinutes={timeBudgetGuideline.time_budget.current_minutes}
          targetMinutes={timeBudgetGuideline.time_budget.target_minutes}
        />
      )}

      {/* Accessible task count for screen readers (announces when tasks return to rail) */}
      <span className="sr-only" aria-live="polite" aria-atomic="true">
        {unscheduledTasks.length} unscheduled task
        {unscheduledTasks.length !== 1 ? "s" : ""}
      </span>

      {/* Urgency sections */}
      <div className="flex-1 overflow-y-auto">
        {overdue.length > 0 && (
          <UrgencySection
            label="Overdue"
            labelColor="text-accent-red"
            count={overdue.length}
            totalMinutes={sumMinutes(overdue)}
            defaultOpen={true}
          >
            <SortableContext
              items={overdue.map((t) => `rail-${t.id}`)}
              strategy={verticalListSortingStrategy}
            >
              {overdue.map((task) => (
                <DraggableTaskChip
                  key={task.id}
                  task={toChipTask(task)}
                  dragId={`rail-${task.id}`}
                  dragData={{ type: "backlog", task }}
                  overdueDays={daysDiff(task.due_date!, selectedDate)}
                  onClick={() => {}}
                />
              ))}
            </SortableContext>
          </UrgencySection>
        )}

        {today.length > 0 && (
          <UrgencySection
            label="Due Today"
            labelColor="text-accent-gold"
            count={today.length}
            totalMinutes={sumMinutes(today)}
            defaultOpen={true}
          >
            <SortableContext
              items={today.map((t) => `rail-${t.id}`)}
              strategy={verticalListSortingStrategy}
            >
              {today.map((task) => (
                <DraggableTaskChip
                  key={task.id}
                  task={toChipTask(task)}
                  dragId={`rail-${task.id}`}
                  dragData={{ type: "backlog", task }}
                  onClick={() => {}}
                />
              ))}
            </SortableContext>
          </UrgencySection>
        )}

        {upcoming.length > 0 && (
          <UrgencySection
            label="Upcoming"
            labelColor="text-text-dim"
            count={upcoming.length}
            totalMinutes={sumMinutes(upcoming)}
            defaultOpen={true}
          >
            <SortableContext
              items={upcoming.map((t) => `rail-${t.id}`)}
              strategy={verticalListSortingStrategy}
            >
              {upcoming.map((task) => (
                <DraggableTaskChip
                  key={task.id}
                  task={toChipTask(task)}
                  dragId={`rail-${task.id}`}
                  dragData={{ type: "backlog", task }}
                  onClick={() => {}}
                />
              ))}
            </SortableContext>
          </UrgencySection>
        )}
      </div>
    </div>
  );
}
