import type { ViewReference } from "../types/conversation";

export function ViewReferenceChip({
  view,
  onOpen,
}: {
  view: ViewReference;
  onOpen: (view: ViewReference) => void;
}) {
  return (
    <button
      type="button"
      data-testid="view-reference"
      onClick={() => onOpen(view)}
      className="inline-flex items-center gap-2 rounded-md border border-border-default bg-bg-card px-3 py-1.5 text-xs text-text-secondary transition-colors hover:border-border-focus hover:text-text-primary"
    >
      <span aria-hidden className="text-accent-gold">
        ▤
      </span>
      <span>{view.title}</span>
    </button>
  );
}
