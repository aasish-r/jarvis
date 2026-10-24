import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import type {
  BoardCard,
  BoardCoachOrderEntry,
  WhiteboardRead,
} from "../types/whiteboard";
import type { ViewComponentAction } from "../viewComponents/registry";
import { useViewActions } from "../viewComponents/ViewActionsContext";
import {
  Button,
  IconButton,
  Input,
  Modal,
  SectionLabel,
  Text,
  useToast,
} from "../ui";
import { rankBoardCoach } from "../api/coaching";
import { filterBacklog } from "../lib/backlogFilter";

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

/** The one-step move the user asked for, and the order it produces. */
function moveWithin(
  list: BoardCard[],
  taskId: string,
  direction: "earlier" | "later",
): { params: Record<string, unknown>; next: BoardCard[] } | null {
  const index = list.findIndex((card) => card.task_id === taskId);
  const target = direction === "earlier" ? index - 1 : index + 1;
  if (index === -1 || target < 0 || target >= list.length) return null;

  const next = [...list];
  const [moved] = next.splice(index, 1);
  next.splice(target, 0, moved);
  const remaining = list.filter((card) => card.task_id !== taskId);
  const before = remaining[target];
  const after = remaining[target - 1];
  const params: Record<string, unknown> = {
    task_id: taskId,
    gesture: "place",
    zone: "someday",
  };
  if (after) params.after_task_id = after.task_id;
  if (before) params.before_task_id = before.task_id;
  return { params, next };
}

/**
 * The backlog drawer over SOMEDAY (#223). Coach order is the default view with
 * a one-line reason per card: the model ranking when it validates, otherwise
 * the read's deterministic order. My order is the card's own `board_rank`. Every reorder is a positioned `board_update` place, so the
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
  const [query, setQuery] = useState("");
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

  // The Coach view asks the coaching endpoint for the model ranking each time
  // the drawer opens in that mode; the read's coach_order stays the fallback
  // (and the reason source once the model answer is unavailable). The board
  // read itself stays deterministic and LLM-free.
  const rankQuery = useQuery({
    queryKey: ["coaching", "board-rank", board?.date ?? ""],
    queryFn: () => rankBoardCoach({ date: board?.date }),
    enabled: open && mode === "coach",
    retry: false,
  });
  const { refetch: refetchRank } = rankQuery;
  const modelRanking = rankQuery.data?.ranking ?? null;
  const rankSource = rankQuery.data?.source ?? null;
  const rankLoading = rankQuery.isFetching && !modelRanking;
  // F-05: reordering while the coach ranking is in flight silently abandoned
  // the Coach view and copied My order. Gate every reorder path on it settling.
  const controlsBlocked = busy || rankLoading;

  if (!open) return null;

  const ranking = modelRanking ?? board?.coach_order ?? lastCoachRanking;
  const reasons = new Map(
    (ranking ?? []).map((entry) => [entry.task_id, entry.reason]),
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

  // Search filters the visible drawer by title, reference or life area — the
  // same predicate the board's SOMEDAY search uses; the count stays honest
  // ("N of M parked") and reordering pauses while filtering.
  const searching = query.trim().length > 0;
  const visible = filterBacklog(displayed, query);

  const visibleReasons = visible
    .map((card) => reasons.get(card.task_id))
    .filter((reason): reason is string => Boolean(reason));
  const parkedDays = visibleReasons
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

  /**
   * Persist an explicit order into `board_rank` with positioned SOMEDAY
   * places. Silent: callers own the toast, so an internal copy never adds a
   * second one. Returns the trust action ids for Undo.
   */
  async function copyOrder(ordered: BoardCard[]): Promise<string[]> {
    if (!viewActions || !componentId) return [];
    const actionIds: string[] = [];
    for (const [index, card] of ordered.entries()) {
      const params: Record<string, unknown> = {
        task_id: card.task_id,
        gesture: "place",
        zone: "someday",
      };
      // Build the order as a chain with a single neighbour per write: the
      // first card goes directly above the second, then each following card
      // goes directly after the card before it. A single neighbour is always
      // valid no matter how the server currently orders the null ranks, while
      // an after+before pair could be inverted relative to the server's
      // created_at tie-break.
      if (index === 0) {
        if (ordered[1]) params.before_task_id = ordered[1].task_id;
      } else {
        params.after_task_id = ordered[index - 1].task_id;
      }
      const result = await viewActions.invokeAction(
        componentId,
        "board_update",
        params,
      );
      if (result.action_id) actionIds.push(result.action_id);
    }
    return actionIds;
  }

  async function reorder(taskId: string, direction: "earlier" | "later") {
    if (!viewActions || !componentId || !actions?.board_update) return;
    // Belt and braces with the disabled controls: a reorder never races the
    // ranking (or a previous write) and flips the mode behind the user's back.
    if (controlsBlocked) return;
    const move = moveWithin(displayed, taskId, direction);
    if (!move) return;
    const previous = ordering;

    // In Coach order the persisted board_rank order can differ from the
    // displayed model order — and with null ranks the server resolves the
    // order by created_at, which the client cannot know. A positioned move is
    // validated against the persisted rank order, so always persist the
    // displayed order first, then apply the requested move on that consistent
    // order. My order never needs this.
    const needsCopy = mode === "coach" && !ordering;

    setBusy(true);
    if (!needsCopy) {
      setOrdering(move.next);
      setMode("mine");
      try {
        const result = await viewActions.invokeAction(
          componentId,
          "board_update",
          move.params,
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
        void refetchRank();
      } catch {
        setOrdering(previous);
        toast({
          message: "That reorder didn't stick.",
          tone: "danger",
        });
      } finally {
        setBusy(false);
      }
      return;
    }

    const copyTarget = displayed;
    const copyIds: string[] = [];
    setOrdering(copyTarget);
    try {
      copyIds.push(...(await copyOrder(copyTarget)));
      const moveResult = await viewActions.invokeAction(
        componentId,
        "board_update",
        move.params,
      );
      const actionIds = [...copyIds];
      if (moveResult.action_id) actionIds.push(moveResult.action_id);
      setOrdering(move.next);
      setMode("mine");
      takenOver.current = true;
      // The internal copy stays silent; this is the one toast for the gesture.
      toast({
        message: "Switched to your order — I'll follow it.",
        actionLabel: actionIds.length > 0 ? "Undo" : undefined,
        onAction:
          actionIds.length > 0 ? () => void undoAll(actionIds) : undefined,
      });
      void refetchRank();
    } catch {
      // Roll the partial copy back so the optimistic order never disagrees
      // with the persisted rank order; then show the existing quiet error.
      for (const actionId of [...copyIds].reverse()) {
        try {
          await viewActions.undoAction(actionId);
        } catch {
          // Best effort: the next board read is authoritative.
        }
      }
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
    if (controlsBlocked) return;
    const ordered = coachOrdered(cards, ranking, board?.date);
    const previous = ordering;
    setBusy(true);
    setOrdering(ordered);
    setMode("mine");
    try {
      const actionIds = await copyOrder(ordered);
      takenOver.current = true;
      toast({
        message: "Coach order is your order now.",
        actionLabel: actionIds.length > 0 ? "Undo" : undefined,
        onAction:
          actionIds.length > 0 ? () => void undoAll(actionIds) : undefined,
      });
      void refetchRank();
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
        {/*
          The modal body is the drawer's scroll container, so the controls stay
          pinned while the card list scrolls beneath them (F-06): mode, search
          and the honest counts are always reachable in a dense backlog.
        */}
        <div
          data-testid="backlog-controls"
          className="sticky top-0 z-10 -mx-5 flex flex-col gap-3 border-b border-border-subtle bg-bg-card px-5 pb-3"
        >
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

          <Input
            aria-label="Search backlog"
            placeholder="Search title, reference or life area"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />

          <div className="flex flex-wrap items-center justify-between gap-2">
            <Text variant="micro" data-testid="backlog-counts">
              {visible.length} of {cards.length} parked
              {olderThanTwoWeeks > 0
                ? ` · ${olderThanTwoWeeks} older than two weeks`
                : ""}
              {oldest !== null ? ` · oldest ${oldest} days` : ""}
            </Text>
            {ranking && ranking.length > 0 ? (
              <Button
                variant="ghost"
                size="sm"
                disabled={controlsBlocked}
                onClick={() => void applyCoachOrder()}
              >
                Use coach order
              </Button>
            ) : null}
          </div>
        </div>

        {mode === "coach" && rankLoading ? (
          <Text variant="dim" data-testid="backlog-rank-loading">
            Ranking your backlog…
          </Text>
        ) : null}
        {mode === "coach" && rankSource === "fallback" ? (
          <Text variant="micro" data-testid="backlog-rank-fallback">
            The coach couldn&apos;t rank from your board just now, so this is
            the plain fallback order.
          </Text>
        ) : null}

        {whyOpen ? (
          <Text variant="dim" data-testid="backlog-why">
            The coach ranks your parked cards from your own board: their due
            dates, how long they have waited, how often you have moved them and
            how long they take. It only points — nothing is created or moved. My
            order is your own position; using coach order copies the suggestion
            once and it is yours from then on.
          </Text>
        ) : null}

        {cards.length === 0 ? (
          <Text variant="dim">Nothing parked. The drawer is empty.</Text>
        ) : visible.length === 0 ? (
          <Text variant="dim" data-testid="backlog-empty">
            No parked cards match “{query.trim()}”.
          </Text>
        ) : (
          <ul className="flex flex-col gap-2">
            {visible.map((card) => {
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
                  {!searching ? (
                    <div className="flex shrink-0 items-center gap-1">
                      <IconButton
                        label={`Move ${card.title} earlier`}
                        disabled={
                          controlsBlocked ||
                          displayed[0]?.task_id === card.task_id
                        }
                        onClick={() => void reorder(card.task_id, "earlier")}
                      >
                        ↑
                      </IconButton>
                      <IconButton
                        label={`Move ${card.title} later`}
                        disabled={
                          controlsBlocked ||
                          displayed[displayed.length - 1]?.task_id ===
                            card.task_id
                        }
                        onClick={() => void reorder(card.task_id, "later")}
                      >
                        ↓
                      </IconButton>
                    </div>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </Modal>
  );
}
