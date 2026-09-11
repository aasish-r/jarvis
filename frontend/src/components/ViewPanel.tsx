import type { ViewReference } from "../types/api";
import { ViewComponentHost } from "../viewComponents";

export function ViewPanel({
  view,
  onClose,
}: {
  view: ViewReference;
  onClose: () => void;
}) {
  return (
    <aside
      role="complementary"
      aria-label={view.title}
      data-testid="view-panel"
      className="fixed inset-y-0 right-0 z-40 flex w-full max-w-[440px] flex-col border-l border-border-default bg-bg-rail shadow-floating"
    >
      <div className="flex items-center justify-between border-b border-border-subtle px-5 py-4">
        <h2 className="font-serif text-lg text-text-primary">{view.title}</h2>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close view"
          className="rounded-md px-2 text-lg leading-none text-text-dim transition-colors hover:text-text-primary"
        >
          ×
        </button>
      </div>
      <div className="flex-1 overflow-y-auto px-5 py-5">
        <ViewComponentHost componentId={view.component_id} payload={view.params} />
      </div>
    </aside>
  );
}
