import type {
  GuidelineProgress,
  PlannerDigitalWellbeing,
} from "../types/planner";
import { DigitalWellbeingRailCard } from "./DigitalWellbeingRailCard";
import { GuidelinesProgress } from "./GuidelinesProgress";

interface Props {
  guidelines: GuidelineProgress[];
  digitalWellbeing?: PlannerDigitalWellbeing;
  /** When true, renders content without the outer aside wrapper (for embedding in a parent container) */
  asFragment?: boolean;
}

/**
 * The Planner's right rail. The board handoff no longer explains "why this
 * plan": it shows one deterministic suggestion, so the rail keeps only the
 * guidelines and digital-wellbeing context a planner session already had.
 */
export function PlannerRail({
  guidelines,
  digitalWellbeing,
  asFragment,
}: Props) {
  const content = (
    <>
      <div className="flex-1 overflow-y-auto px-4 py-4">
        {digitalWellbeing && (
          <DigitalWellbeingRailCard digitalWellbeing={digitalWellbeing} />
        )}
      </div>

      {/* Bottom section: Guidelines progress pinned at bottom */}
      <div className="mt-auto px-4 py-3 border-t border-border-subtle">
        <div className="text-micro uppercase tracking-wider text-text-dim mb-2">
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
