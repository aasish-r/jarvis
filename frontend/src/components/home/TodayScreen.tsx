import { useMemo, useState } from "react";
import { useBoardCoach } from "../../hooks/useBoardCoach";
import { useWhiteboard } from "../../hooks/useWhiteboard";
import { useWhiteboardActions } from "../../hooks/useWhiteboardActions";
import { getViewComponent } from "../../viewComponents/registry";
import type { BoardCard } from "../../types/whiteboard";
import { Heading, LoadingText, TaskRow, type TaskRowMenuItem } from "../../ui";
import { BacklogDrawer } from "../BacklogDrawer";
import { BoardTaskDetailModal } from "../BoardTaskDetailModal";
import {
  orderToday,
  rowMeta,
  rowNote,
  rowState,
  todayHeading,
} from "./todayList";
import { TodayAddLine } from "./TodayAddLine";
import { TodaySide } from "./TodaySide";

const WHITEBOARD_ID = "tasks.whiteboard";

/**
 * Home screen 1: today's tasks as one plain list. Cross a row off in place,
 * skip, move or delete from its menu, find or add a task on the add line. No
 * other zones, no running-Focus strip (the top bar's chip owns the session).
 */
export function TodayScreen({
  addedViewIds,
}: {
  /** Views the owner added to Home; their facts are not repeated here. */
  addedViewIds: ReadonlySet<string>;
}) {
  const actions = getViewComponent(WHITEBOARD_ID)?.actions;
  const { board, loading } = useWhiteboard();
  const boardActions = useWhiteboardActions(board, WHITEBOARD_ID, actions);
  const coach = useBoardCoach({ board, componentId: WHITEBOARD_ID, actions });
  const [detailTaskId, setDetailTaskId] = useState<string | null>(null);
  const [backlogOpen, setBacklogOpen] = useState(false);

  const cards = useMemo(
    () => orderToday(boardActions.zones),
    [boardActions.zones],
  );
  const openCards = cards.filter((card) => rowState(card) === "open");
  const onTodayIds = useMemo(
    () => new Set(cards.map((card) => card.task_id)),
    [cards],
  );

  function menuFor(card: BoardCard): TaskRowMenuItem[] {
    const state = rowState(card);
    const open = () => setDetailTaskId(card.task_id);
    if (state === "skipped") {
      return [
        { key: "details", label: "Open details", onSelect: open },
        {
          key: "restore",
          label: "Restore",
          onSelect: () => boardActions.unskip(card),
        },
        {
          key: "delete",
          label: "Delete",
          danger: true,
          separated: true,
          onSelect: () => boardActions.remove(card),
        },
      ];
    }
    const index = openCards.findIndex((item) => item.task_id === card.task_id);
    const previous =
      state === "open" && index > 0 ? openCards[index - 1] : null;
    const next =
      state === "open" && index !== -1 ? (openCards[index + 1] ?? null) : null;
    const items: TaskRowMenuItem[] = [
      { key: "details", label: "Open details", onSelect: open },
    ];
    if (state === "open") {
      items.push(
        {
          key: "skip",
          label: "Skip",
          onSelect: () => boardActions.skip(card),
        },
        {
          key: "earlier",
          label: "Move earlier",
          disabled: previous === null,
          onSelect: () =>
            previous &&
            boardActions.place(card, "today", {
              beforeTaskId: previous.task_id,
            }),
        },
        {
          key: "later",
          label: "Move later",
          disabled: next === null,
          onSelect: () =>
            next &&
            boardActions.place(card, "today", { afterTaskId: next.task_id }),
        },
      );
    }
    items.push({
      key: "delete",
      label: "Delete",
      danger: true,
      separated: true,
      onSelect: () => boardActions.remove(card),
    });
    return items;
  }

  return (
    <div className="grid gap-8 px-4 py-6 md:grid-cols-[minmax(0,1fr)_16rem] md:px-8">
      <div className="min-w-0">
        <Heading as="h2" variant="section">
          {todayHeading(board?.date)}
        </Heading>
        {loading && !board ? <LoadingText /> : null}
        <ul className="mt-3 flex flex-col" aria-label="Today's tasks">
          {cards.map((card) => {
            const state = rowState(card);
            return (
              <TaskRow
                key={card.task_id}
                title={card.title}
                state={state}
                meta={rowMeta(card)}
                note={rowNote(card)}
                busy={boardActions.busyTaskId === card.task_id}
                onToggle={
                  state === "skipped"
                    ? undefined
                    : () =>
                        state === "done"
                          ? boardActions.restore(card)
                          : boardActions.complete(card)
                }
                menu={menuFor(card)}
              />
            );
          })}
        </ul>
        <TodayAddLine
          onTodayIds={onTodayIds}
          backlogCount={board?.counts.someday ?? 0}
          onPull={boardActions.pull}
          onCreate={boardActions.create}
          onOpenBacklog={() => setBacklogOpen(true)}
        />
      </div>
      {board ? (
        <TodaySide board={board} coach={coach} addedViewIds={addedViewIds} />
      ) : null}
      {backlogOpen ? (
        <BacklogDrawer
          open
          onClose={() => setBacklogOpen(false)}
          board={board}
          componentId={WHITEBOARD_ID}
          actions={actions}
        />
      ) : null}
      {detailTaskId ? (
        <BoardTaskDetailModal
          taskId={detailTaskId}
          onChanged={() => void coach.refresh(detailTaskId)}
          onClose={() => setDetailTaskId(null)}
        />
      ) : null}
    </div>
  );
}
