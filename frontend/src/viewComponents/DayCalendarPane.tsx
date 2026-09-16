import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { formatLocalDate } from "../lib/dates";
import { cadenceLabel } from "../lib/recurrence";
import type { DayPlan, TimeBlockOut } from "../types/planner";
import {
  Button,
  Chip,
  IconButton,
  LifeAreaChip,
  LoadingText,
  Popover,
  useToast,
} from "../ui";
import { useDayPlan } from "../hooks/useDayPlan";
import { PaneDayGrid } from "../components/PaneDayGrid";
import type { ViewComponentProps } from "./registry";
import { useViewActions } from "./ViewActionsContext";

export interface DayCalendarPanePayload extends Record<string, unknown> {
  date: string;
}

function shiftDate(date: string, days: number): string {
  const next = new Date(`${date}T00:00:00`);
  next.setDate(next.getDate() + days);
  return formatLocalDate(next);
}

function dayLabel(date: string, isToday: boolean): string {
  if (isToday) return "Today";
  const parsed = new Date(`${date}T00:00:00`);
  return parsed.toLocaleDateString(undefined, { weekday: "long" });
}

function dateLabel(date: string): string {
  const parsed = new Date(`${date}T00:00:00`);
  return parsed.toLocaleDateString(undefined, {
    weekday: "short",
    day: "numeric",
    month: "short",
  });
}

function timePart(value: string): string {
  return value.includes("T") ? value.slice(11, 16) : value.slice(0, 5);
}

function timeRange(block: TimeBlockOut): string {
  const start = timePart(block.starts_at);
  return block.ends_at ? `${start} – ${timePart(block.ends_at)}` : start;
}

function formatElapsed(startsAt: string, now: Date): string {
  const seconds = Math.max(
    0,
    Math.floor((now.getTime() - new Date(startsAt).getTime()) / 1000),
  );
  const minutes = Math.floor(seconds / 60);
  return `${String(minutes).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
}

function humanize(value: string): string {
  return value
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

/**
 * The `planner.dayCalendar` Pane: a self-contained, grid-only day calendar the
 * Assistant surfaces beside the conversation. It fetches its own day, supports
 * day navigation, completion, move/resize, a compact slot popover, and the
 * running-focus pill. Creating and editing beyond time/delete still flows
 * through chat, so this stays a glanceable surface rather than the Planner.
 */
export function DayCalendarPane({
  payload,
  componentId,
  actions,
}: ViewComponentProps<DayCalendarPanePayload>) {
  const [date, setDate] = useState(payload.date);
  const [seededDate, setSeededDate] = useState(payload.date);
  const [now, setNow] = useState(() => new Date());
  const [open, setOpen] = useState<{
    block: TimeBlockOut;
    x: number;
    y: number;
  } | null>(null);
  const { dayPlan, loading } = useDayPlan(date);
  const queryClient = useQueryClient();
  const viewActions = useViewActions();
  const showToast = useToast();

  // Follow a new payload date the Assistant shows without discarding the
  // user's own ‹ › navigation in between (React's prop-change reset pattern).
  if (payload.date !== seededDate) {
    setSeededDate(payload.date);
    setDate(payload.date);
  }

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const blocks = dayPlan?.scheduled_blocks ?? [];
  const running = blocks.find((block) => block.status === "in_progress") ?? null;
  const isToday = date === formatLocalDate(now);

  async function invalidate() {
    await queryClient.invalidateQueries({ queryKey: ["dayPlan", date] });
  }

  async function handleComplete(blockId: string) {
    if (!viewActions || !componentId || !actions?.complete) return;
    queryClient.setQueryData<DayPlan>(["dayPlan", date], (prev) =>
      prev
        ? {
            ...prev,
            scheduled_blocks: prev.scheduled_blocks.map((block) =>
              block.id === blockId ? { ...block, status: "done" } : block,
            ),
          }
        : prev,
    );
    try {
      const result = await viewActions.invokeAction(componentId, "complete", {
        block_id: blockId,
      });
      if (result.status === "pending") {
        showToast({ message: "Confirm this in the panel to finish." });
        await invalidate();
        return;
      }
      if (result.status === "blocked") {
        showToast({
          message: result.message ?? "That slot can't be completed.",
          tone: "danger",
        });
        await invalidate();
        return;
      }
      const output = (result.output ?? {}) as {
        summary?: unknown;
        milestone?: unknown;
      };
      const summary =
        typeof output.summary === "string"
          ? output.summary
          : "Done — that counts.";
      const milestone =
        typeof output.milestone === "string" ? output.milestone : null;
      await invalidate();
      showToast({ message: milestone ? `${summary} ${milestone}` : summary });
    } catch {
      await invalidate();
      showToast({
        message: "Couldn't mark that done. Try again.",
        tone: "danger",
      });
    }
  }

  async function handleUncomplete(blockId: string) {
    if (!viewActions || !componentId || !actions?.uncomplete) return;
    queryClient.setQueryData<DayPlan>(["dayPlan", date], (prev) =>
      prev
        ? {
            ...prev,
            scheduled_blocks: prev.scheduled_blocks.map((block) =>
              block.id === blockId ? { ...block, status: "planned" } : block,
            ),
          }
        : prev,
    );
    try {
      const result = await viewActions.invokeAction(componentId, "uncomplete", {
        block_id: blockId,
      });
      if (result.status === "blocked") {
        showToast({
          message: result.message ?? "That slot can't be reopened.",
          tone: "danger",
        });
        await invalidate();
        return;
      }
      await invalidate();
      showToast({ message: "Reopened — back to planned." });
    } catch {
      await invalidate();
      showToast({
        message: "Couldn't reopen that slot. Try again.",
        tone: "danger",
      });
    }
  }

  async function handleUpdateSlot(
    blockId: string,
    next: { starts_at?: string; ends_at?: string },
  ) {
    if (!viewActions || !componentId || !actions?.update_slot) return;
    queryClient.setQueryData<DayPlan>(["dayPlan", date], (prev) =>
      prev
        ? {
            ...prev,
            scheduled_blocks: prev.scheduled_blocks.map((block) =>
              block.id === blockId ? { ...block, ...next } : block,
            ),
          }
        : prev,
    );
    try {
      const result = await viewActions.invokeAction(componentId, "update_slot", {
        block_id: blockId,
        ...next,
      });
      if (result.status === "blocked") {
        showToast({
          message: result.message ?? "That change isn't allowed.",
          tone: "danger",
        });
      }
    } catch {
      showToast({
        message: "Couldn't move that slot. Try again.",
        tone: "danger",
      });
    } finally {
      await invalidate();
    }
  }

  async function handleDelete(block: TimeBlockOut) {
    if (!viewActions || !componentId || !actions?.delete_slot) return;
    setOpen(null);
    try {
      const result = await viewActions.invokeAction(componentId, "delete_slot", {
        block_id: block.id,
      });
      if (result.status === "pending") {
        showToast({ message: "Confirm in the panel to remove it." });
        return;
      }
      if (result.status === "blocked") {
        showToast({
          message: result.message ?? "That slot can't be removed.",
          tone: "danger",
        });
        return;
      }
      await invalidate();
    } catch {
      showToast({
        message: "Couldn't remove that slot. Try again.",
        tone: "danger",
      });
    }
  }

  async function handleFinishFocus(blockId: string) {
    if (!viewActions || !componentId || !actions?.finish_focus) return;
    try {
      const result = await viewActions.invokeAction(componentId, "finish_focus", {
        block_id: blockId,
      });
      if (result.status === "blocked") {
        showToast({
          message: result.message ?? "No focus session is running.",
          tone: "danger",
        });
        return;
      }
      await invalidate();
    } catch {
      showToast({
        message: "Couldn't end the focus session. Try again.",
        tone: "danger",
      });
    }
  }

  return (
    <div className="space-y-3" data-testid="day-calendar-pane">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-serif text-lg text-text-primary">
          {dayLabel(date, isToday)}
        </h2>
        <div className="flex items-center gap-1">
          <IconButton
            label="Previous day"
            onClick={() => setDate(shiftDate(date, -1))}
          >
            ‹
          </IconButton>
          <span className="text-xs text-text-muted">{dateLabel(date)}</span>
          <IconButton
            label="Next day"
            onClick={() => setDate(shiftDate(date, 1))}
          >
            ›
          </IconButton>
        </div>
      </div>

      {running && (
        <div
          className="inline-flex items-center gap-2 rounded-pill bg-accent-gold-pale px-2.5 py-1 text-tiny font-medium text-accent-gold-dark"
          data-testid="focus-pill"
        >
          <span className="h-2 w-2 rounded-full bg-accent-gold" />
          <span>Focusing</span>
          <span className="font-mono">
            {formatElapsed(running.starts_at, now)}
          </span>
          <span aria-hidden="true">·</span>
          <button
            type="button"
            data-testid="finish-focus"
            className="text-accent-gold-dark underline"
            onClick={() => void handleFinishFocus(running.id)}
          >
            End
          </button>
        </div>
      )}

      {loading && !dayPlan ? (
        <LoadingText>Loading day…</LoadingText>
      ) : (
        <PaneDayGrid
          date={date}
          blocks={blocks}
          now={now}
          onMove={handleUpdateSlot}
          onResize={handleUpdateSlot}
          onComplete={handleComplete}
          onUncomplete={handleUncomplete}
          onOpen={(block, anchor) => setOpen({ block, ...anchor })}
          scrollToNow
        />
      )}

      <Popover
        open={open !== null}
        onClose={() => setOpen(null)}
        x={open?.x}
        y={open?.y}
        width={260}
        padded={false}
        role="dialog"
      >
        {open && (
          <div className="space-y-2 p-3" data-testid="slot-popover">
            <div>
              <h3 className="text-sm font-medium text-text-primary">
                {open.block.title}
              </h3>
              <p className="mt-0.5 text-xs text-text-muted">
                {timeRange(open.block)} · {humanize(open.block.block_type)}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-1">
              {open.block.recurrence && (
                <Chip variant="gold" size="sm" micro>
                  ↻ {cadenceLabel(open.block.recurrence)}
                </Chip>
              )}
              {open.block.life_area && (
                <LifeAreaChip lifeArea={open.block.life_area} />
              )}
            </div>
            {open.block.notes && (
              <p className="text-xs italic text-text-muted">
                {open.block.notes}
              </p>
            )}
            {open.block.tasks.length > 0 && (
              <ul className="space-y-0.5">
                {open.block.tasks.map((task) => (
                  <li key={task.id} className="text-xs text-text-secondary">
                    {task.title}
                  </li>
                ))}
              </ul>
            )}
            <div className="flex justify-end pt-1">
              <Button
                variant="danger"
                size="sm"
                data-testid="slot-delete"
                onClick={() => void handleDelete(open.block)}
              >
                Delete
              </Button>
            </div>
          </div>
        )}
      </Popover>
    </div>
  );
}
