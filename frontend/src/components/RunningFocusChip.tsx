import { useContext, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useDayPlan } from "../hooks/useDayPlan";
import { SlotFollowUpContext } from "../hooks/useSlotFollowUp";
import { useViewActionInvoker } from "../hooks/useViewActionInvoker";
import { todayLocalIso } from "../lib/dates";
import { formatElapsed } from "../lib/plannerSlots";
import { isRunning } from "../lib/slotStatus";
import { Button } from "../ui";
import { getViewComponent } from "../viewComponents/registry";

/**
 * The one place a running Focus session shows and ends, on every route. It
 * reads today's running focus block from the same `GET /planner/day` query the
 * Planner uses, so there is no endpoint of its own. Finish runs the
 * `finish_focus` action on `planner.dayCalendar` (capability
 * `planner.finish_focus`), then hands the block to the Planner's finished-slot
 * editor and focus check-in (`SlotFollowUpContext`).
 */
export function RunningFocusChip() {
  const { dayPlan } = useDayPlan(todayLocalIso());
  const running =
    dayPlan?.scheduled_blocks.find(
      (block) => block.block_type === "focus" && isRunning(block),
    ) ?? null;
  const actions = getViewComponent("planner.dayCalendar")?.actions;
  const invoker = useViewActionInvoker("planner.dayCalendar", actions);
  const followUp = useContext(SlotFollowUpContext);
  const navigate = useNavigate();
  const [now, setNow] = useState(() => new Date());
  const runningId = running?.id;

  useEffect(() => {
    if (!runningId) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- sync the clock when a session appears
    setNow(new Date());
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, [runningId]);

  if (!running) return null;
  const blockId = running.id;
  const finishing = invoker.busyItemId === blockId;

  async function finish() {
    await invoker.run({
      actionId: "finish_focus",
      itemId: blockId,
      params: { block_id: blockId },
      failureMessage: "Couldn't end the focus session. Try again.",
      onSuccess: () => {
        // The finished-slot editor lives on the Planner's grid.
        followUp?.setFinishedBlockId(blockId);
        navigate("/planner");
      },
    });
  }

  return (
    <div
      role="group"
      aria-label="Focus session running"
      data-testid="running-focus-chip"
      className="inline-flex h-11 items-center gap-2 rounded-pill bg-bg-chip pl-3 pr-1 text-sm text-text-primary"
    >
      <span
        aria-hidden="true"
        className="h-2 w-2 shrink-0 rounded-full bg-accent-gold"
      />
      <span>Focusing</span>
      <span
        className="font-semibold tabular-nums text-accent-umber"
        data-testid="running-focus-timer"
      >
        {formatElapsed(running.starts_at, now)}
      </span>
      <Button
        variant="gold-outline"
        size="sm"
        onClick={() => void finish()}
        disabled={finishing}
      >
        {finishing ? "Ending…" : "Finish"}
      </Button>
    </div>
  );
}
