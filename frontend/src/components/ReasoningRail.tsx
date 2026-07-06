import type {
  GuidelineProgress,
  PlannerDigitalWellbeing,
  PlannerTaskSummary,
  ProposedDayPlan,
} from "../types/api";
import { DigitalWellbeingRailCard } from "./DigitalWellbeingRailCard";
import { GuidelinesProgress } from "./GuidelinesProgress";
import { GuidelinesProjection } from "./GuidelinesProjection";
import { PlanMyDayButton } from "./PlanMyDayButton";
import { ReasoningTimeline } from "./ReasoningTimeline";
import { SkippedTasksSection } from "./SkippedTasksSection";
import { StrategyCard } from "./StrategyCard";

interface Props {
  guidelines: GuidelineProgress[];
  digitalWellbeing?: PlannerDigitalWellbeing;
  /** When true, renders content without the outer aside wrapper (for embedding in a parent container) */
  asFragment?: boolean;
  /** AI proposal data (null when no proposal active) */
  proposal?: ProposedDayPlan | null;
  /** Per-block status map */
  blockStatuses?: Record<number, "pending" | "accepted" | "rejected"> | null;
  /** All unscheduled tasks (used for title lookup) */
  unscheduledTasks?: PlannerTaskSummary[];
  /** Callback for hovering a timeline item (bidirectional highlight) */
  onHoverBlock?: (index: number | null) => void;
  /** Currently highlighted block index */
  highlightedBlockIndex?: number | null;
  /** Visible proposal indices when planner area filtering is active */
  visibleProposedBlockIndices?: number[];
  /** Trigger AI plan generation */
  onGenerate?: () => void;
  /** Whether generation is in progress */
  isGenerating?: boolean;
  /** Whether a proposal exists */
  hasProposal?: boolean;
}

export function ReasoningRail({
  guidelines,
  digitalWellbeing,
  asFragment,
  proposal,
  blockStatuses,
  unscheduledTasks = [],
  onHoverBlock,
  highlightedBlockIndex,
  visibleProposedBlockIndices,
  onGenerate,
  isGenerating = false,
  hasProposal = false,
}: Props) {
  const hasActiveProposal = proposal !== null && proposal !== undefined;

  const content = (
    <>
      {/* Top section: Plan my day CTA */}
      {onGenerate && (
        <div className="px-4 pt-4 pb-2">
          <PlanMyDayButton
            onClick={onGenerate}
            isGenerating={isGenerating}
            hasProposal={hasProposal}
          />
        </div>
      )}

      {/* Middle section: scrollable reasoning content */}
      <div className="flex-1 overflow-y-auto px-4 py-4">
        {digitalWellbeing && (
          <DigitalWellbeingRailCard digitalWellbeing={digitalWellbeing} />
        )}
        {hasActiveProposal ? (
          <>
            <StrategyCard summary={proposal.plan_summary} />
            <ReasoningTimeline
              blocks={proposal.blocks}
              blockStatuses={
                (blockStatuses as Record<
                  number,
                  "pending" | "accepted" | "rejected"
                >) ?? {}
              }
              unscheduledTasks={unscheduledTasks}
              visibleProposedBlockIndices={visibleProposedBlockIndices}
              onHoverBlock={onHoverBlock ?? (() => {})}
              highlightedBlockIndex={highlightedBlockIndex ?? null}
            />
            <SkippedTasksSection
              skippedTasks={proposal.skipped_tasks}
              allTasks={unscheduledTasks}
            />
          </>
        ) : (
          <>
            <div className="text-[10px] uppercase tracking-wider text-accent-gold mb-1">
              Jarvis
            </div>
            <p className="text-[11px] text-text-muted">
              Once you schedule tasks, Jarvis will explain why this plan makes
              sense.
            </p>
          </>
        )}
      </div>

      {/* Bottom section: Guidelines progress pinned at bottom */}
      <div className="mt-auto px-4 py-3 border-t border-border-subtle">
        {hasActiveProposal ? (
          <GuidelinesProjection
            guidelines={guidelines}
            proposedBlocks={proposal.blocks}
          />
        ) : (
          <>
            <div className="text-[9px] uppercase tracking-wider text-text-dim mb-2">
              Guidelines
            </div>
            <GuidelinesProgress guidelines={guidelines} />
          </>
        )}
      </div>
    </>
  );

  if (asFragment) {
    return content;
  }

  return (
    <aside className="w-[260px] shrink-0 border-l border-border-subtle bg-bg-rail flex flex-col h-full">
      {content}
    </aside>
  );
}
