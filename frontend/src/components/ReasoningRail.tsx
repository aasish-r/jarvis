import type { GuidelineProgress } from "../types/api";
import { GuidelinesProgress } from "./GuidelinesProgress";

interface Props {
  guidelines: GuidelineProgress[];
  /** When true, renders content without the outer aside wrapper (for embedding in a parent container) */
  asFragment?: boolean;
}

export function ReasoningRail({ guidelines, asFragment }: Props) {
  const content = (
    <>
      {/* Top section: AI reasoning placeholder */}
      <div className="flex-1 overflow-y-auto px-4 py-4">
        <div className="text-[10px] uppercase tracking-wider text-accent-gold mb-1">
          Jarvis
        </div>
        <p className="text-[11px] text-text-muted">
          Once you schedule tasks, Jarvis will explain why this plan makes sense.
        </p>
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
