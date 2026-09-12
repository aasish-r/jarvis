import { useDroppable } from "@dnd-kit/core";
import {
  SortableContext,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useBacklog } from "../hooks/useBacklog";
import { useInsights } from "../hooks/useInsights";
import { usePlanWeek } from "../hooks/usePlanWeek";
import { useScheduleTask } from "../hooks/useScheduleTask";
import { formatLocalDate } from "../lib/dates";
import { tasksPageStore, useTasksPageStore } from "../stores/tasksPageStore";
import type { ArrangementItem, TaskResponse } from "../types/tasks";
import { DraggableTaskChip } from "./DraggableTaskChip";

function getMonday(d: Date): Date {
  const day = d.getDay();
  const diff = d.getDate() - day + (day === 0 ? -6 : 1);
  return new Date(d.getFullYear(), d.getMonth(), diff);
}

const SEVERITY_DOT: Record<string, string> = {
  critical: "text-accent-red",
  warning: "text-accent-gold",
  info: "text-text-dim",
};

export function JarvisTasksRail() {
  const monday = useMemo(() => getMonday(new Date()), []);
  const weekStart = formatLocalDate(monday);
  const today = formatLocalDate(new Date());

  const { tasks: backlog } = useBacklog();
  const { insights } = useInsights(weekStart);
  const planWeek = usePlanWeek();
  const { schedule } = useScheduleTask(weekStart);
  const { openTaskDetail } = useTasksPageStore();

  const [suggestions, setSuggestions] = useState<ArrangementItem[]>([]);
  const [weekSummary, setWeekSummary] = useState<string | null>(null);
  const [suggesting, setSuggesting] = useState(false);
  const [acceptProgress, setAcceptProgress] = useState<string | null>(null);

  const removeSuggestion = useCallback((taskId: string) => {
    setSuggestions((prev) => prev.filter((s) => s.task_id !== taskId));
  }, []);

  useEffect(() => {
    tasksPageStore.register({ removeSuggestion });
    return () => tasksPageStore.register({ removeSuggestion: null });
  }, [removeSuggestion]);

  const { setNodeRef: setBacklogDropRef, isOver: isBacklogOver } = useDroppable(
    {
      id: "rail-backlog",
      data: { zone: "backlog" },
    },
  );

  const overdueTasks = useMemo(() => {
    return backlog
      .filter(
        (t) =>
          t.status === "scheduled" &&
          t.scheduled_date &&
          t.scheduled_date < today,
      )
      .map((t) => ({
        task: t,
        overdueDays: Math.floor(
          (new Date().getTime() -
            new Date(t.scheduled_date + "T00:00:00").getTime()) /
            (1000 * 60 * 60 * 24),
        ),
      }));
  }, [backlog, today]);

  const unscheduledTasks = useMemo(
    () => backlog.filter((t) => t.status === "confirmed"),
    [backlog],
  );

  async function handlePlanWeek() {
    setSuggesting(true);
    try {
      const result = await planWeek.mutateAsync(weekStart);
      const filtered = result.arrangements.filter(
        (a) => a.suggested_date >= today,
      );
      if (filtered.length === 0) {
        setSuggestions([]);
        setWeekSummary(null);
        return;
      }
      setSuggestions(filtered);
      setWeekSummary(result.week_summary);
    } catch {
      // Error shown inline via planWeek.isError
    } finally {
      setSuggesting(false);
    }
  }

  function handleAcceptSuggestion(item: ArrangementItem) {
    const task = backlog.find((t) => t.id === item.task_id);
    if (!task) return;
    schedule({
      task,
      date: item.suggested_date,
      time: item.suggested_time ?? undefined,
    });
    setSuggestions((prev) => prev.filter((s) => s.task_id !== item.task_id));
  }

  async function handleAcceptAll() {
    const remaining = [...suggestions];
    let successCount = 0;
    let failCount = 0;
    for (let i = 0; i < remaining.length; i++) {
      setAcceptProgress(`Scheduling ${i + 1} of ${remaining.length}...`);
      const item = remaining[i];
      const task = backlog.find((t) => t.id === item.task_id);
      if (!task) {
        failCount++;
        continue;
      }
      try {
        schedule({
          task,
          date: item.suggested_date,
          time: item.suggested_time ?? undefined,
        });
        successCount++;
      } catch {
        failCount++;
      }
    }
    setSuggestions([]);
    setWeekSummary(null);
    setAcceptProgress(
      failCount > 0
        ? `Scheduled ${successCount} of ${remaining.length}. ${failCount} failed.`
        : null,
    );
  }

  function handleSkip() {
    setSuggestions([]);
    setWeekSummary(null);
  }

  function handleChipClick(task: TaskResponse) {
    openTaskDetail?.(task);
  }

  const hasSuggestions = suggestions.length > 0;
  const suggestionsByDay = useMemo(() => {
    const groups: Record<string, ArrangementItem[]> = {};
    for (const s of suggestions) {
      if (!groups[s.suggested_date]) groups[s.suggested_date] = [];
      groups[s.suggested_date].push(s);
    }
    return Object.entries(groups).sort(([a], [b]) => a.localeCompare(b));
  }, [suggestions]);

  // State B — Suggestions
  if (hasSuggestions) {
    return (
      <div className="flex flex-col h-full">
        <div className="px-6 py-5">
          <div className="text-tiny uppercase tracking-wider text-accent-gold mb-1">
            Jarvis suggests
          </div>
          <p className="text-body-sm text-text-muted">
            Here&rsquo;s how I&rsquo;d arrange your week.
          </p>
        </div>

        <div className="flex-1 overflow-y-auto px-6">
          {weekSummary && (
            <div className="bg-bg-card border border-border-default rounded-md p-3 mb-4">
              <p className="text-label text-text-muted italic leading-relaxed">
                &ldquo;{weekSummary}&rdquo;
              </p>
            </div>
          )}

          {suggestionsByDay.map(([dateStr, items]) => {
            const d = new Date(dateStr + "T00:00:00");
            const label = d.toLocaleDateString("en-US", {
              weekday: "short",
              month: "short",
              day: "numeric",
            });
            return (
              <div key={dateStr} className="mb-4">
                <div className="text-micro uppercase tracking-wider text-text-dim mb-2">
                  {label}
                </div>
                <div className="space-y-1.5">
                  <SortableContext
                    items={items.map((item) => `suggestion-${item.task_id}`)}
                    strategy={verticalListSortingStrategy}
                  >
                    {items.map((item) => {
                      const task = backlog.find((t) => t.id === item.task_id);
                      if (!task) return null;
                      return (
                        <DraggableTaskChip
                          key={item.task_id}
                          task={task}
                          dragId={`suggestion-${item.task_id}`}
                          dragData={{
                            type: "suggestion",
                            task,
                            suggestedTime: item.suggested_time,
                            reasoning: item.reasoning,
                          }}
                          suggestedTime={item.suggested_time}
                          reasoning={item.reasoning}
                          onAccept={() => handleAcceptSuggestion(item)}
                          onClick={() => handleChipClick(task)}
                        />
                      );
                    })}
                  </SortableContext>
                </div>
              </div>
            );
          })}

          {acceptProgress && (
            <p className="text-label text-text-muted italic mt-2">
              {acceptProgress}
            </p>
          )}
        </div>

        <div className="px-6 py-4 border-t border-border-subtle flex gap-2">
          <button
            onClick={handleAcceptAll}
            className="flex-1 bg-accent-gold text-white py-2 rounded-md text-label font-semibold"
          >
            Accept all
          </button>
          <button
            onClick={handleSkip}
            className="flex-1 border border-border-default text-text-dim py-2 rounded-md text-label"
          >
            Skip
          </button>
        </div>
      </div>
    );
  }

  // State A — Idle
  return (
    <div className="flex flex-col h-full">
      <div className="px-6 py-5">
        <div className="text-tiny uppercase tracking-wider text-accent-gold mb-1">
          Jarvis
        </div>
        <p className="text-body-sm text-text-muted">Planning your week</p>
      </div>

      <div className="flex-1 overflow-y-auto px-6" ref={setBacklogDropRef}>
        {insights.length > 0 && (
          <div className="bg-bg-card border border-border-default rounded-md p-3 mb-4">
            <div className="text-micro uppercase tracking-wider text-accent-gold mb-2">
              Notices
            </div>
            <div className="space-y-2">
              {insights.map((insight, i) => (
                <div key={i} className="flex gap-2 items-start">
                  <span
                    className={`text-label mt-0.5 ${SEVERITY_DOT[insight.severity] ?? "text-text-dim"}`}
                  >
                    &#9679;
                  </span>
                  <div>
                    <div className="text-label text-text-primary">
                      {insight.message}
                    </div>
                    {insight.detail && (
                      <div className="text-tiny text-text-dim">
                        {insight.detail}
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        <button
          onClick={handlePlanWeek}
          disabled={suggesting || backlog.length === 0}
          className="w-full bg-accent-gold text-white py-2.5 rounded-md text-xs font-semibold disabled:opacity-50 mb-4"
        >
          {suggesting
            ? "Thinking…"
            : planWeek.isError
              ? "Couldn't get suggestions — try again"
              : "Plan my week"}
        </button>

        {isBacklogOver && (
          <div className="border-2 border-dashed border-accent-gold rounded-md p-3 mb-3 text-center">
            <span className="text-label text-accent-gold">
              Drop to unschedule
            </span>
          </div>
        )}

        <div className="text-micro uppercase tracking-wider text-text-dim mb-2">
          Backlog &middot; {backlog.length} tasks
        </div>

        {backlog.length === 0 && (
          <p className="text-label text-text-dim italic">
            Backlog is empty &mdash; add tasks to get started.
          </p>
        )}

        <div className="space-y-1.5">
          <SortableContext
            items={[
              ...overdueTasks.map(({ task }) => `backlog-${task.id}`),
              ...unscheduledTasks.map((task) => `backlog-${task.id}`),
            ]}
            strategy={verticalListSortingStrategy}
          >
            {overdueTasks.map(({ task, overdueDays }) => (
              <DraggableTaskChip
                key={task.id}
                task={task}
                dragId={`backlog-${task.id}`}
                dragData={{ type: "backlog", task }}
                overdueDays={overdueDays}
                onClick={() => handleChipClick(task)}
              />
            ))}
            {unscheduledTasks.map((task) => (
              <DraggableTaskChip
                key={task.id}
                task={task}
                dragId={`backlog-${task.id}`}
                dragData={{ type: "backlog", task }}
                onClick={() => handleChipClick(task)}
              />
            ))}
          </SortableContext>
        </div>
      </div>
    </div>
  );
}
