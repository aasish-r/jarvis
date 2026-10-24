import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { cancelSlot, snoozeSlot } from "../api/planner";
import type { DayPlan } from "../types/planner";

interface UsePlannerNotificationActionsArgs {
  dayPlan: DayPlan | null | undefined;
  refetch: () => void;
}

/**
 * Owns the deep-link actions a notification can carry into the Planner. A
 * `?slot_id=…&action=snooze|cancel` link runs once (guarded by a ref) and
 * reports the outcome; a `?action=checkin` link is validated against the
 * current day plan before the check-in surface opens. The hook also exposes
 * the current message and the URL transitions the notification UI triggers.
 */
export function usePlannerNotificationActions({
  dayPlan,
  refetch,
}: UsePlannerNotificationActionsArgs) {
  const [searchParams, setSearchParams] = useSearchParams();
  const [notificationMessage, setNotificationMessage] = useState<string | null>(
    null,
  );
  const handledNotificationAction = useRef<string | null>(null);
  const notificationSlotId = searchParams.get("slot_id");
  const notificationAction = searchParams.get("action");
  const notificationBlock = dayPlan?.scheduled_blocks.find(
    (block) => block.id === notificationSlotId,
  );

  useEffect(() => {
    if (
      !notificationSlotId ||
      !notificationAction ||
      notificationAction === "checkin" ||
      // `resolve` selects and highlights the block (the Planner owns it); it is
      // not a snooze/cancel action.
      notificationAction === "resolve"
    )
      return;
    if (notificationAction !== "snooze" && notificationAction !== "cancel") {
      queueMicrotask(() =>
        setNotificationMessage(
          "This notification action is no longer available.",
        ),
      );
      return;
    }
    const key = `${notificationSlotId}:${notificationAction}`;
    if (handledNotificationAction.current === key) return;
    handledNotificationAction.current = key;
    const run =
      notificationAction === "snooze"
        ? snoozeSlot(notificationSlotId).then((result) =>
            result.recommend_replan
              ? "Moved 10 minutes later. Consider cancelling or replanning this slot."
              : "Moved 10 minutes later.",
          )
        : cancelSlot(notificationSlotId).then(() => "Slot cancelled.");
    run
      .then((message) => {
        setNotificationMessage(message);
        refetch();
      })
      .catch(() => setNotificationMessage("This slot was already changed."));
  }, [notificationAction, notificationSlotId, refetch]);

  useEffect(() => {
    if (!notificationSlotId || notificationAction !== "checkin" || !dayPlan)
      return;
    if (
      notificationBlock?.block_type === "focus" &&
      notificationBlock.status === "planned"
    )
      return;
    queueMicrotask(() =>
      setNotificationMessage("This slot was already changed."),
    );
    const next = new URLSearchParams(searchParams);
    next.delete("action");
    setSearchParams(next, { replace: true });
  }, [
    dayPlan,
    notificationAction,
    notificationBlock,
    notificationSlotId,
    searchParams,
    setSearchParams,
  ]);

  const requestAction = (action: "snooze" | "cancel") => {
    const next = new URLSearchParams(searchParams);
    next.set("action", action);
    setSearchParams(next, { replace: true });
  };

  const clearAction = () => {
    const next = new URLSearchParams(searchParams);
    next.delete("action");
    setSearchParams(next, { replace: true });
  };

  return {
    notificationMessage,
    setNotificationMessage,
    notificationBlock,
    notificationAction,
    notificationSlotId,
    requestSnooze: () => requestAction("snooze"),
    requestCancel: () => requestAction("cancel"),
    clearAction,
  };
}
