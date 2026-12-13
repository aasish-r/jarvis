import { useCallback, useRef, useState, type ReactNode } from "react";
import { useWhiteboard } from "../hooks/useWhiteboard";
import { useBoardCoach, type BoardCoachState } from "../hooks/useBoardCoach";
import { useLogQuota, type QuotaLog } from "../hooks/useQuotas";
import {
  useWhiteboardActions,
  type WhiteboardActionHandlers,
} from "../hooks/useWhiteboardActions";
import {
  type BoardCard,
  type BoardEvidence,
  type BoardZones,
  type WhiteboardRead,
} from "../types/whiteboard";
import { type WhiteboardViewPayload } from "../types/whiteboard";
import { type QuotaCard } from "../types/tasks";
import { LoadingText, useIsMobileLayout, useIsWideLayout } from "../ui";
import { BacklogDrawer } from "../components/BacklogDrawer";
import { BoardTaskDetailModal } from "../components/BoardTaskDetailModal";
import { CoachMargin } from "../components/CoachMargin";
import { usePlannerHandoff } from "../components/PlannerHandoff";
import { type BoardSuggestion } from "../api/coaching";
import { type ViewComponentAction, type ViewComponentProps } from "./registry";
import { BoardHeader } from "./whiteboard/BoardHeader";
import { DndBoardCanvas } from "./whiteboard/DndBoard";
import { MobileBoardList } from "./whiteboard/MobileBoard";
import { EmptyBoard, PlainBoardCanvas } from "./whiteboard/ZoneFrames";
import { withCoachTriggers } from "./whiteboard/boardHandlers";
import { EMPTY_ZONES, type LaterRow, ZONES } from "./whiteboard/constants";

export type { WhiteboardViewPayload } from "../types/whiteboard";

function BoardCanvas({
  zones,
  quotas,
  evidence,
  quotaLog,
  onLogQuota,
  crossedOnly,
  boardActions,
  laterRow,
  onToggleLater,
  onOpenBacklog,
  onOpenCard,
  onRequestDelete,
}: {
  zones: BoardZones;
  quotas: QuotaCard[];
  evidence: BoardEvidence[];
  quotaLog?: QuotaLog;
  onLogQuota?: (seriesId: string) => void;
  crossedOnly: boolean;
  boardActions: WhiteboardActionHandlers | null;
  laterRow: LaterRow;
  onToggleLater: () => void;
  onOpenBacklog?: () => void;
  onOpenCard?: (card: BoardCard) => void;
  onRequestDelete?: (card: BoardCard) => void;
}) {
  return boardActions ? (
    <DndBoardCanvas
      zones={zones}
      quotas={quotas}
      evidence={evidence}
      quotaLog={quotaLog}
      onLogQuota={onLogQuota}
      crossedOnly={crossedOnly}
      boardActions={boardActions}
      laterRow={laterRow}
      onToggleLater={onToggleLater}
      onOpenBacklog={onOpenBacklog}
      onOpenCard={onOpenCard}
      onRequestDelete={onRequestDelete}
    />
  ) : (
    <PlainBoardCanvas
      zones={zones}
      quotas={quotas}
      evidence={evidence}
      crossedOnly={crossedOnly}
      laterRow={laterRow}
      onToggleLater={onToggleLater}
    />
  );
}

function BoardSurface({
  date,
  zones,
  quotas,
  evidence,
  quotaLog,
  onLogQuota,
  isMobile,
  isWide,
  boardActions,
  coach,
  onOpenSuggestionTask,
  onPlanToday,
  onOpenBacklog,
  onOpenCard,
  onRequestDelete,
}: {
  date?: string | null;
  zones: BoardZones;
  /** The derived, still-unmet quota cards the read embedded. */
  quotas: QuotaCard[];
  /** The derived Missed/owed lines the read embedded (additive). */
  evidence: BoardEvidence[];
  quotaLog?: QuotaLog;
  onLogQuota?: (seriesId: string) => void;
  isMobile: boolean;
  /** Wide desktop: the coach becomes the right-hand margin column. */
  isWide: boolean;
  boardActions: WhiteboardActionHandlers | null;
  coach: BoardCoachState | null;
  /** Open the card a coach suggestion names; absent on a read-only preview. */
  onOpenSuggestionTask?: (suggestion: BoardSuggestion) => void;
  onPlanToday?: () => void;
  onOpenBacklog?: () => void;
  onOpenCard?: (card: BoardCard) => void;
  onRequestDelete?: (card: BoardCard) => void;
}) {
  const coachSlot: ReactNode = coach ? (
    <CoachMargin
      layout={isMobile ? "mobile" : "desktop"}
      observation={coach.observation}
      ambientLine={coach.ambientLine}
      suggestions={coach.suggestions}
      more={coach.more}
      busySuggestionId={coach.acceptingSuggestionId}
      onDismiss={() => void coach.dismiss()}
      onAcceptSuggestion={(suggestion) =>
        void coach.acceptSuggestion(suggestion)
      }
      onDiscussSuggestion={(suggestion) =>
        void coach.discussSuggestion(suggestion)
      }
      onOpenSuggestionTask={onOpenSuggestionTask}
    />
  ) : null;

  // A board carrying only quota notes is not empty: the notes live in TODAY
  // without being task cards, so they must keep the canvas (and their Log it
  // gesture) on screen.
  const empty =
    quotas.length === 0 &&
    evidence.length === 0 &&
    ZONES.every((zone) => zones[zone.id].length === 0);
  const crossedOnly =
    zones.crossed_off.length > 0 &&
    ZONES.every(
      (zone) => zone.id === "crossed_off" || zones[zone.id].length === 0,
    );

  // Starts folded: the day is the default screen, the rest is one row away.
  const [laterOpen, setLaterOpen] = useState(false);
  const laterCount = zones.this_week.length + zones.someday.length;
  const laterRow: LaterRow = { open: laterOpen, count: laterCount };
  const toggleLater = () => setLaterOpen((open) => !open);

  const boardBody = empty ? (
    <EmptyBoard />
  ) : (
    <BoardCanvas
      zones={zones}
      quotas={quotas}
      evidence={evidence}
      quotaLog={quotaLog}
      onLogQuota={onLogQuota}
      crossedOnly={crossedOnly}
      boardActions={boardActions}
      laterRow={laterRow}
      onToggleLater={toggleLater}
      onOpenBacklog={onOpenBacklog}
      onOpenCard={onOpenCard}
      onRequestDelete={onRequestDelete}
    />
  );

  if (isMobile) {
    return (
      <div
        data-testid="whiteboard-view"
        className="flex min-h-0 flex-1 flex-col"
      >
        <MobileBoardList
          zones={zones}
          quotas={quotas}
          evidence={evidence}
          quotaLog={quotaLog}
          onLogQuota={onLogQuota}
          crossedOnly={crossedOnly}
          boardActions={boardActions}
          laterRow={laterRow}
          onToggleLater={toggleLater}
          coachSlot={coachSlot}
          onPlanToday={onPlanToday}
          onOpenBacklog={onOpenBacklog}
          onOpenCard={onOpenCard}
        />
      </div>
    );
  }

  return (
    <div data-testid="whiteboard-view" className="flex min-h-0 flex-1 flex-col">
      {/* One scroll for the whole middle pane: the header scrolls away with the
          board, and the coach column shares the page instead of holding its own
          scrollbar beside a page that could not move. */}
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="flex min-h-full flex-col">
          <BoardHeader date={date} zones={zones} onPlanToday={onPlanToday} />
          <div className="flex flex-1">
            <div className="flex min-w-0 flex-1 flex-col px-4 pb-6">
              {!isWide && coachSlot ? (
                <div className="mb-3">{coachSlot}</div>
              ) : null}
              {boardBody}
            </div>
            {isWide ? (
              <aside
                data-testid="whiteboard-coach-column"
                aria-label="Coach"
                className="w-[178px] shrink-0 border-l border-border-subtle px-3 py-3 xl:w-[224px]"
              >
                {coachSlot}
              </aside>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
}

function InteractiveBoard({
  board,
  componentId,
  actions,
  isMobile,
  onPlanToday,
}: {
  board: WhiteboardRead | null;
  componentId: string;
  actions: Record<string, ViewComponentAction>;
  isMobile: boolean;
  onPlanToday?: () => void;
}) {
  const boardActions = useWhiteboardActions(board, componentId, actions);
  const coach = useBoardCoach({ board, componentId, actions });
  const coachedActions = withCoachTriggers(boardActions, coach);
  const quotaLog = useLogQuota();
  const handoff = usePlannerHandoff();
  const isWide = useIsWideLayout();
  const [backlogOpen, setBacklogOpen] = useState(false);
  // The card is a Task summary; the detail editor fetches the full record.
  const [detailTaskId, setDetailTaskId] = useState<string | null>(null);
  // The card whose editor reported a write. Cleared on open and on close, so a
  // burst of edits in one visit produces exactly one coach re-read.
  const changedTaskId = useRef<string | null>(null);

  const openDetail = useCallback((taskId: string) => {
    changedTaskId.current = null;
    setDetailTaskId(taskId);
  }, []);

  const openCard = useCallback(
    (card: BoardCard) => openDetail(card.task_id),
    [openDetail],
  );

  // Every way out of the detail runs this: a write that landed asks the coach to
  // re-read the board once the editor closes, so suggestions reflect the new board.
  function closeDetail() {
    const changed = changedTaskId.current;
    changedTaskId.current = null;
    setDetailTaskId(null);
    if (changed) void coach.refresh(changed);
  }

  // The explicit prop still wins (a host or test can supply it); otherwise the
  // shell's route context sends TODAY's manual order straight to the Planner.
  const planToday =
    onPlanToday ??
    (handoff && board
      ? () =>
          handoff({
            date: board.date,
            taskIds: coachedActions.zones.today.map((card) => card.task_id),
          })
      : undefined);

  return (
    <>
      <BoardSurface
        date={board?.date}
        zones={coachedActions.zones}
        quotas={board?.quotas ?? []}
        evidence={board?.evidence ?? []}
        quotaLog={quotaLog}
        onLogQuota={(seriesId) => void quotaLog.log(seriesId)}
        isMobile={isMobile}
        isWide={isWide}
        boardActions={coachedActions}
        coach={coach}
        onOpenSuggestionTask={(suggestion) => openDetail(suggestion.task_id)}
        onPlanToday={planToday}
        onOpenBacklog={() => setBacklogOpen(true)}
        onOpenCard={openCard}
        onRequestDelete={boardActions.remove}
      />
      {backlogOpen ? (
        <BacklogDrawer
          open
          onClose={() => setBacklogOpen(false)}
          board={board}
          componentId={componentId}
          actions={actions}
        />
      ) : null}
      {detailTaskId ? (
        <BoardTaskDetailModal
          taskId={detailTaskId}
          onChanged={() => {
            if (detailTaskId !== null) changedTaskId.current = detailTaskId;
          }}
          onClose={closeDetail}
        />
      ) : null}
    </>
  );
}

export interface WhiteboardViewProps extends ViewComponentProps<WhiteboardViewPayload> {
  /**
   * Ticket #223's planner handoff seam. The mobile "Put today on the calendar"
   * action is wired when this callback is supplied; until then it is inert.
   */
  onPlanToday?: () => void;
}

/**
 * `tasks.whiteboard`: the warm paper board from the one board read. It
 * self-fetches (`useWhiteboard`) because the idle home has no Assistant payload.
 * When the host supplies the action allowlist every gesture goes through the
 * Conversation trust spine; without it the board renders read-only.
 */
export function WhiteboardView({
  payload,
  componentId,
  actions,
  onPlanToday,
}: WhiteboardViewProps) {
  const { board, loading } = useWhiteboard(payload.date);
  const isMobile = useIsMobileLayout();
  const isWide = useIsWideLayout();

  if (loading) {
    return (
      <div
        data-testid="whiteboard-view"
        className="flex min-h-0 flex-1 flex-col p-4"
      >
        <LoadingText />
      </div>
    );
  }

  if (componentId && actions) {
    return (
      <InteractiveBoard
        board={board}
        componentId={componentId}
        actions={actions}
        isMobile={isMobile}
        onPlanToday={onPlanToday}
      />
    );
  }

  return (
    <BoardSurface
      date={board?.date}
      zones={board?.zones ?? EMPTY_ZONES}
      quotas={board?.quotas ?? []}
      evidence={board?.evidence ?? []}
      isMobile={isMobile}
      isWide={isWide}
      boardActions={null}
      coach={null}
      onPlanToday={onPlanToday}
    />
  );
}
