import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useDeleteSlot } from "../hooks/usePlannerSlots";
import { RecurrenceScopeDialog } from "../components/RecurrenceScopeDialog";
import { formatLocalDate } from "../lib/dates";
import { formatEffortCategory, formatTimeRange } from "../lib/plannerSlots";
import { cadenceLabel } from "../lib/recurrence";
import type { DayPlan, RecurrenceScope, TimeBlockOut } from "../types/planner";
import {
  Button,
  Chip,
  IconButton,
  LifeAreaChip,
  LoadingText,
  Popover,
  Text,
  useToast,
} from "../ui";
import { useDayPlan } from "../hooks/useDayPlan";
import {
  completionMessage,
  useViewActionInvoker,
} from "../hooks/useViewActionInvoker";
import { queryKeys } from "../lib/queryKeys";
import { CancelBlockPopover } from "../components/CancelBlockPopover";
import { PaneDayGrid } from "../components/PaneDayGrid";
import type { ViewComponentProps } from "./registry";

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

/**
 * The `planner.dayCalendar` Pane: a self-contained, grid-only day calendar the
 * Assistant surfaces beside the conversation. It fetches its own day, supports
 * day navigation, completion, move/resize, a compact slot popover
 * and the block's cancel popover (optional reason, same gesture as the
 * Planner's slot editor). A running session's Finish lives in the top bar's
 * running-focus chip, not in this Pane. Creating and editing beyond
 * time/cancel still flows through chat, so this stays a glanceable surface
 * rather than the Planner.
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
  const { deleteSlot } = useDeleteSlot();
  const toast = useToast();
  const [deleteTarget, setDeleteTarget] = useState<TimeBlockOut | null>(null);
  const [cancelTarget, setCancelTarget] = useState<{
    block: TimeBlockOut;
    x: number;
    y: number;
  } | null>(null);
  const { dayPlan, loading } = useDayPlan(date);
  const queryClient = useQueryClient();
  const invoker = useViewActionInvoker(componentId, actions);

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
  const isToday = date === formatLocalDate(now);

  /**
   * Recover the day after an optimistic write the server did not execute — a
   * pending confirmation or a failed call. A successful invoke declares its own
   * `dayPlan:<date>` effect, which the action seam awaits before resolving.
   */
  async function invalidate() {
    await queryClient.invalidateQueries({ queryKey: queryKeys.dayPlan(date) });
  }

  /** Apply one optimistic patch to the cached day plan. */
  function patchDayPlan(patch: (prev: DayPlan) => DayPlan) {
    queryClient.setQueryData<DayPlan>(queryKeys.dayPlan(date), (prev) =>
      prev ? patch(prev) : prev,
    );
  }

  function setBlockStatus(blockId: string, status: "done" | "planned") {
    patchDayPlan((prev) => ({
      ...prev,
      scheduled_blocks: prev.scheduled_blocks.map((block) =>
        block.id === blockId ? { ...block, status } : block,
      ),
    }));
  }

  function setBlockSpan(
    blockId: string,
    next: { starts_at?: string; ends_at?: string },
  ) {
    patchDayPlan((prev) => ({
      ...prev,
      scheduled_blocks: prev.scheduled_blocks.map((block) =>
        block.id === blockId ? { ...block, ...next } : block,
      ),
    }));
  }

  function handleComplete(blockId: string) {
    void invoker.run({
      actionId: "complete",
      itemId: blockId,
      params: { block_id: blockId },
      optimistic: {
        apply: () => setBlockStatus(blockId, "done"),
        rollback: invalidate,
      },
      pendingMessage: "Confirm this in the conversation to finish.",
      successMessage: (result) => completionMessage(result.output),
      failureMessage: "Couldn't mark that done. Try again.",
    });
  }

  function handleUncomplete(blockId: string) {
    void invoker.run({
      actionId: "uncomplete",
      itemId: blockId,
      params: { block_id: blockId },
      optimistic: {
        apply: () => setBlockStatus(blockId, "planned"),
        rollback: invalidate,
      },
      pendingMessage: "Confirm this in the conversation to reopen.",
      successMessage: "Reopened — back to planned.",
      failureMessage: "Couldn't reopen that slot. Try again.",
    });
  }

  function handleUpdateSlot(
    blockId: string,
    next: { starts_at?: string; ends_at?: string },
  ) {
    void invoker.run({
      actionId: "update_slot",
      itemId: blockId,
      params: { block_id: blockId, ...next },
      optimistic: {
        apply: () => setBlockSpan(blockId, next),
        rollback: invalidate,
      },
      pendingMessage: "Confirm this in the conversation to move it.",
      failureMessage: "Couldn't move that slot. Try again.",
    });
  }

  /**
   * The block popover's delete control is the cancel gesture's anchor: it hands
   * over to the compact reason popover, which writes the one planner cancel
   * (reason stored on the block). The old `delete_slot` view action is no
   * longer invoked here.
   */
  async function runDelete(block: TimeBlockOut, scope: RecurrenceScope) {
    try {
      await deleteSlot(block, scope);
    } catch {
      toast({
        message: "Couldn't delete the slot. Try again.",
        tone: "danger",
      });
    }
  }

  function startDelete(block: TimeBlockOut) {
    setOpen(null);
    if (block.series_id) {
      setDeleteTarget(block);
    } else {
      void runDelete(block, "this");
    }
  }

  function openCancel(block: TimeBlockOut, anchor: HTMLElement) {
    const rect = anchor.getBoundingClientRect();
    setOpen(null);
    setCancelTarget({ block, x: rect.left, y: rect.bottom + 4 });
  }

  return (
    <div className="space-y-3" data-testid="day-calendar-pane">
      {/* The panel header already titles this view ("Your day"), so the day is
          the navigator's label, not a second heading. */}
      <div className="flex items-center justify-between gap-2">
        <Text as="p" variant="body-strong" data-testid="day-calendar-day">
          {dayLabel(date, isToday)}
        </Text>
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
                {formatTimeRange(open.block.starts_at, open.block.ends_at)} ·{" "}
                {formatEffortCategory(open.block.block_type)}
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
            <div className="flex justify-end gap-1 pt-1">
              <Button
                variant="danger"
                size="sm"
                data-testid="slot-delete"
                onClick={() => startDelete(open.block)}
              >
                Delete
              </Button>
              {open.block.status === "planned" && (
                <Button
                  variant="danger"
                  size="sm"
                  data-testid="slot-cancel"
                  onClick={(event) =>
                    openCancel(open.block, event.currentTarget)
                  }
                >
                  Cancel block
                </Button>
              )}
            </div>
          </div>
        )}
      </Popover>

      <RecurrenceScopeDialog
        open={deleteTarget !== null}
        action="delete"
        occurrenceDate={
          deleteTarget ? deleteTarget.starts_at.slice(0, 10) : undefined
        }
        occurrenceTime={
          deleteTarget ? deleteTarget.starts_at.slice(11, 16) : undefined
        }
        onSelect={(scope) => {
          const target = deleteTarget;
          setDeleteTarget(null);
          if (target) void runDelete(target, scope);
        }}
        onClose={() => setDeleteTarget(null)}
      />

      {cancelTarget && (
        <CancelBlockPopover
          block={cancelTarget.block}
          x={cancelTarget.x}
          y={cancelTarget.y}
          onDismiss={() => setCancelTarget(null)}
          onCommitted={() => setCancelTarget(null)}
        />
      )}
    </div>
  );
}
