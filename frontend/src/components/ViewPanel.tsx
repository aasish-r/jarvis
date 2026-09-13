import type { ViewReference } from "../types/conversation";
import { ViewComponentHost } from "../viewComponents";

export function ViewPanel({
  view,
}: {
  view: ViewReference;
}) {
  return (
    <section className="flex min-h-0 flex-1 flex-col" data-testid="view-panel">
      <header className="border-b border-border-subtle px-6 py-4">
        <h2 className="font-serif text-lg text-text-primary">{view.title}</h2>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-6">
        <ViewComponentHost componentId={view.component_id} payload={view.params} />
      </div>
    </section>
  );
}
