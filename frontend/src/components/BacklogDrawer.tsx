import { useEffect, useRef, useState } from "react";
import type {
  BoardCard,
  BoardCoachOrderEntry,
  WhiteboardRead,
} from "../types/whiteboard";
import type { ViewComponentAction } from "../viewComponents/registry";
import { useViewActions } from "../viewComponents/ViewActionsContext";
import { Button, IconButton, Modal, SectionLabel, Text, useToast } from "../ui";

export interface BacklogDrawerProps {
  open: boolean;
  onClose(): void;
  board: WhiteboardRead | null;
  componentId?: string;
  actions?: Record<string, ViewComponentAction>;
}

type DrawerMode = "coach" | "mine";

/** Coach order: due within seven days, then parked, moves, quick wins, id. */
function fallbackCoachOrder(
  cards: BoardCard[],
  day: string | undefined,
): BoardCard[] {
  const horizon = day
    ? new Date(new Date(`${day}T12:00:00`).getTime() + 7 * 86_400_000)
        .toISOString()
        .slice(0, 10)
    : null;
  return [...cards].sort((a, b) => {
    const dueSoon = (card: BoardCard) =>
      card.due_date !== null && horizon !== null && card.due_date <= horizon;
    if (dueSoon(a) !== dueSoon(b)) return dueSoon(a) ? -1 : 1;
    if ((a.due_date ?? "") !== (b.due_date ?? "")) {
      return (a.due_date ?? "\uffff").localeCompare(b.due_date ?? "\uffff");
    }
    if (a.deferred_count !== b.deferred_count) {
      return b.deferred_count - a.deferred_count;
    }
    const minutes = (card: BoardCard) =>
      card.estimated_minutes ?? Number.MAX_SAFE_INTEGER;
    if (minutes(a) !== minutes(b)) return minutes(a) - minutes(b);
    return a.task_id.localeCompare(b.task_id);
  });
}

function rankOrder(cards: BoardCard[]): BoardCard[] {
  return cards
    .map((card, index) => ({ card, index }))
    .sort((a, b) => {
      const rankA = a.card.board_rank;
      const rankB = b.card.board_rank;
      if (rankA === null && rankB === null) return a.index - b.index;
      if (rankA === null) return 1;
      if (rankB === null) return -1;
      if (rankA !== rankB) return rankA - rankB;
      return a.index - b.index;
    })
    .map(({ card }) => card);
}

function coachOrdered(
  cards: BoardCard[],
  ranking: BoardCoachOrderEntry[] | null,
  day: string | undefined,
): BoardCard[] {
  if (!ranking || ranking.length === 0) return fallbackCoachOrder(cards, day);
  const position = new Map(
    ranking.map((entry, index) => [entry.task_id, index]),
  );
  return [...cards].sort((a, b) => {
    const posA = position.get(a.task_id) ?? Number.MAX_SAFE_INTEGER;
    const posB = position.get(b.task_id) ?? Number.MAX_SAFE_INTEGER;
    if (posA !== posB) return posA - posB;
    return a.task_id.localeCompare(b.task_id);
  });
}

/**
 * The backlog drawer over SOMEDAY (#223). Coach order is the default view with
 * a deterministic one-line reason per card; My order is the card's own
 * `board_rank`. Every reorder is a positioned `board_update` place, so the
 * rank persists and the read's derived mode flips to `mine`. TODAY is never
 * reordered here.
 */
export function BacklogDrawer({
  open,
  onClose,
  board,
  componentId,
  actions,
}: BacklogDrawerProps) {
  const viewActions = useViewActions();
  const toast = useToast();
  const cards = board?.zones.someday ?? [];
  const [mode, setMode] = useState<DrawerMode>(board?.order_mode ?? "coach");
  const [ordering, setOrdering] = useState<BoardCard[] | null>(null);
  const [whyOpen, setWhyOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const takenOver = useRef(false);
  // Keep the last coach ranking for the session: a drag switches the read to
  // My order and the next read no longer carries `coach_order`.
  const [lastCoachRanking, setLastCoachRanking] = useState<
    BoardCoachOrderEntry[] | null
  >(board?.coach_order ?? null);
  useEffect(() => {
    if (board?.order_mode === "coach" && board.coach_order) {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- cache the coach view before a drag flips the read to My order
      setLastCoachRanking(board.coach_order);
    }
  }, [board]);

  if (!open) return null;

  const ranking = board?.coach_order ?? lastCoachRanking;
  const reasons = new Map(
    (board?.coach_order ?? ranking ?? []).map((entry) => [
      entry.task_id,
      entry.reason,
    ]),
  );
  const displayed =
    ordering ??
    (mode === "coach"
      ? coachOrdered(cards, ranking, board?.date)
      : rankOrder(cards));

  const coachPick = coachOrdered(cards, ranking, board?.date)[0];
  const startHereReason = coachPick
    ? (reasons.get(coachPick.task_id) ?? "The coach would start here")
    : "";

  const parkedDays = [...reasons.values()]
    .map((reason) => /^Parked (\d+) days$/.exec(reason))
    .filter((match): match is RegExpExecArray => match !== null)
    .map((match) => Number(match[1]));
  const olderThanTwoWeeks = parkedDays.filter((days) => days > 14).length;
  const oldest = parkedDays.length > 0 ? Math.max(...parkedDays) : null;

  async function undoOne(actionId: string) {
    if (!viewActions) return;
    try {
      await viewActions.undoAction(actionId);
      setOrdering(null);
    } catch {
      toast({ message: "Couldn't undo that reorder.", tone: "danger" });
    }
  }

  async function reorder(taskId: string, direction: "earlier" | "later") {
    if (!viewActions || !componentId || !actions?.board_update) return;
    const index = displayed.findIndex((card) => card.task_id === taskId);
    const target = direction === "earlier" ? index - 1 : index + 1;
    if (index === -1 || target < 0 || target >= displayed.length) return;

    const next = [...displayed];
    const [moved] = next.splice(index, 1);
    next.splice(target, 0, moved);
    const remaining = displayed.filter((card) => card.task_id !== taskId);
    const before = remaining[target];
    const after = remaining[target - 1];
    const params: Record<string, unknown> = {
      task_id: taskId,
      gesture: "place",
      zone: "someday",
    };
    if (after) params.after_task_id = after.task_id;
    if (before) params.before_task_id = before.task_id;

    const previous = ordering;
    setOrdering(next);
    setMode("mine");
    setBusy(true);
    try {
      const result = await viewActions.invokeAction(
        componentId,
        "board_update",
        params,
      );
      if (!takenOver.current) {
        takenOver.current = true;
        toast({
          message: "Switched to your order — I'll follow it.",
          actionLabel: result.action_id ? "Undo" : undefined,
          onAction: result.action_id
            ? () => void undoOne(result.action_id!)
            : undefined,
        });
      } else {
        toast({ message: "Reordered." });
      }
    } catch {
      setOrdering(previous);
      toast({
        message: "That reorder didn't stick.",
        tone: "danger",
      });
    } finally {
      setBusy(false);
    }
  }

  async function applyCoachOrder() {
    if (!viewActions || !componentId || !actions?.board_update || !ranking) {
      return;
    }
    const ordered = coachOrdered(cards, ranking, board?.date);
    const current = rankOrder(cards);
    const actionIds: string[] = [];
    const previous = ordering;
    setBusy(true);
    setOrdering(ordered);
    setMode("mine");
    try {
      let previousId: string | undefined;
      for (const [index, card] of ordered.entries()) {
        const params: Record<string, unknown> = {
          task_id: card.task_id,
          gesture: "place",
          zone: "someday",
        };
        if (previousId) {
          params.after_task_id = previousId;
        } else if (current[0] && current[0].task_id !== card.task_id) {
          // Anchor the first copy above the current top so its rank is written.
          params.before_task_id = current[0].task_id;
        }
        const result = await viewActions.invokeAction(
          componentId,
          "board_update",
          params,
        );
        if (result.action_id) actionIds.push(result.action_id);
        previousId = card.task_id;
        if (index === ordered.length - 1) break;
      }
      takenOver.current = true;
      toast({
        message: "Coach order is your order now.",
        actionLabel: actionIds.length > 0 ? "Undo" : undefined,
        onAction:
          actionIds.length > 0 ? () => void undoAll(actionIds) : undefined,
      });
    } catch {
      setOrdering(previous);
      toast({
        message: "Couldn't copy the coach order.",
        tone: "danger",
      });
    } finally {
      setBusy(false);
    }
  }

  async function undoAll(actionIds: string[]) {
    if (!viewActions) return;
    for (const actionId of [...actionIds].reverse()) {
      try {
        await viewActions.undoAction(actionId);
      } catch {
        toast({ message: "Couldn't undo that copy.", tone: "danger" });
      }
    }
    setOrdering(null);
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Backlog"
      eyebrow="Someday"
      size="lg"
    >
      <div data-testid="backlog-drawer" className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant={mode === "coach" ? "ghost" : "text"}
            size="sm"
            aria-pressed={mode === "coach"}
            data-testid="backlog-mode-coach"
            onClick={() => {
              setMode("coach");
              setOrdering(null);
            }}
          >
            Coach order
          </Button>
          <Button
            variant={mode === "mine" ? "ghost" : "text"}
            size="sm"
            aria-pressed={mode === "mine"}
            data-testid="backlog-mode-mine"
            onClick={() => {
              setMode("mine");
              setOrdering(null);
            }}
          >
            My order
          </Button>
          <Button
            variant="text"
            size="sm"
            onClick={() => setWhyOpen((open) => !open)}
            aria-expanded={whyOpen}
          >
            Why this order?
          </Button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <Text variant="micro" data-testid="backlog-counts">
            {cards.length} parked
            {olderThanTwoWeeks > 0
              ? ` · ${olderThanTwoWeeks} older than two weeks`
              : ""}
            {oldest !== null ? ` · oldest ${oldest} days` : ""}
          </Text>
          {ranking ? (
            <Button
              variant="ghost"
              size="sm"
              disabled={busy}
              onClick={() => void applyCoachOrder()}
            >
              Use coach order
            </Button>
          ) : null}
        </div>

        {whyOpen ? (
          <Text variant="dim" data-testid="backlog-why">
            Coach order is deterministic: due within seven days first, then
            parked days, then moves, then quick wins, then the oldest stable
            tie-break. My order is your own position; using coach order copies
            it once and it is yours from then on.
          </Text>
        ) : null}

        {displayed.length === 0 ? (
          <Text variant="dim">Nothing parked. The drawer is empty.</Text>
        ) : (
          <ul className="flex flex-col gap-2">
            {displayed.map((card, index) => {
              const reason = reasons.get(card.task_id);
              return (
                <li
                  key={card.task_id}
                  data-testid={`backlog-card-${card.task_id}`}
                  data-title={card.title}
                  className="flex items-start gap-2 rounded-md border border-border-subtle bg-bg-card p-2"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-baseline gap-2">
                      <SectionLabel>{card.reference}</SectionLabel>
                      <Text variant="body-strong">{card.title}</Text>
                    </div>
                    {reason && mode === "coach" ? (
                      <Text variant="dim">{reason}</Text>
                    ) : null}
                    {mode === "mine" &&
                    startHereReason &&
                    coachPick?.task_id === card.task_id ? (
                      <span
                        data-testid="start-here-chip"
                        className="inline-flex items-center gap-1 text-micro text-accent-gold-dark"
                      >
                        Start here · {startHereReason}
                      </span>
                    ) : null}
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    <IconButton
                      label={`Move ${card.title} earlier`}
                      disabled={busy || index === 0}
                      onClick={() => void reorder(card.task_id, "earlier")}
                    >
                      ↑
                    </IconButton>
                    <IconButton
                      label={`Move ${card.title} later`}
                      disabled={busy || index === displayed.length - 1}
                      onClick={() => void reorder(card.task_id, "later")}
                    >
                      ↓
                    </IconButton>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </Modal>
  );
}
