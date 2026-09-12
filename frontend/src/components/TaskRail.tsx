import { useMemo } from "react";
import { Link } from "react-router-dom";
import {
  SortableContext,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import type { GuidelineProgress, TaskSummaryOut } from "../types/planner";
import type { TaskResponse } from "../types/tasks";
import { DraggableTaskChip } from "./DraggableTaskChip";
import { UrgencySection } from "./UrgencySection";

interface Props {
  unscheduledTasks: TaskSummaryOut[];
  guidelines: GuidelineProgress[];
  selectedDate: string;
}

/** Map PlannerTaskSummary to Task-compatible shape for DraggableTaskChip */
function toChipTask(task: TaskSummaryOut): TaskResponse {
  return {
    id: task.id,
    user_id: "",
    reference_number: 0,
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
  void guidelines;

  const { overdue, today, upcoming } = useMemo(() => {
    const o: TaskSummaryOut[] = [];
    const t: TaskSummaryOut[] = [];
    const u: TaskSummaryOut[] = [];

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
    const byPriority = (a: TaskSummaryOut, b: TaskSummaryOut) =>
      a.priority - b.priority;
    o.sort(byPriority);
    t.sort(byPriority);
    u.sort(byPriority);

    return { overdue: o, today: t, upcoming: u };
  }, [unscheduledTasks, selectedDate]);

  const sumMinutes = (tasks: TaskSummaryOut[]) =>
    tasks.reduce((acc, t) => acc + (t.estimated_minutes ?? 0), 0);

  if (unscheduledTasks.length === 0) {
    return (
      <div className="w-[240px] shrink-0 border-r border-border-subtle bg-bg-rail flex flex-col h-full">
        <div className="flex-1 flex items-center justify-center px-4">
          <div className="text-center">
            <p className="text-label text-text-dim italic mb-2">
              No tasks yet. Add some tasks and they&apos;ll appear here for
              scheduling.
            </p>
            <Link
              to="/tasks"
              className="text-label text-accent-gold hover:underline"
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
