import type {
  GuidelineProgress,
  PlannerDigitalWellbeing,
  PlannerTaskSummary,
  ProposedDayPlan,
} from "../types/api";
import { DigitalWellbeingRailCard } from "./DigitalWellbeingRailCard";
import { GuidelinesProgress } from "./GuidelinesProgress";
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
  softWarnings?: Array<{ guideline_id: string; detail: string }>;
  question?: { prompt: string; choices: Array<{ id: string; label: string }> } | null;
  onAnswerQuestion?: (answer: string) => void;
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
  softWarnings = [],
  question,
  onAnswerQuestion,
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
        {question ? (
          <div className="rounded-md border border-accent-gold-pale bg-[rgba(200,155,99,0.04)] p-3">
            <div className="text-[10px] uppercase tracking-wider text-accent-gold">Jarvis needs your call</div>
            <p className="mt-2 text-[12px] text-text-primary">{question.prompt}</p>
            <div className="mt-3 space-y-2">{question.choices.map((choice) => <button key={choice.id} type="button" onClick={() => onAnswerQuestion?.(choice.id)} className="w-full rounded border border-border-default px-2 py-2 text-left text-xs text-text-primary hover:bg-bg-page">{choice.label}</button>)}</div>
          </div>
        ) : hasActiveProposal ? (
          <>
            <StrategyCard summary={proposal.plan_summary} />
            {softWarnings.map((warning) => (
              <div
                key={`${warning.guideline_id}-${warning.detail}`}
                className="mb-3 rounded-md border border-accent-gold-pale bg-[rgba(200,155,99,0.04)] p-3 text-[12px] leading-relaxed text-text-secondary"
              >
                {warning.detail}
              </div>
            ))}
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
        <div className="text-[9px] uppercase tracking-wider text-text-dim mb-2">
          Guidelines
        </div>
        <GuidelinesProgress guidelines={guidelines} />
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
