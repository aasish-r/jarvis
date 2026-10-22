import type { ViewReference } from "../types/conversation";
import { ViewComponentHost } from "../viewComponents";

export function ViewPanel({
  view,
  scroll = true,
}: {
  view: ViewReference;
  /**
   * When true (the standalone single-view host) the panel fills its parent and
   * scrolls its own body. When stacked inside a PanelSet the set owns scrolling
   * and the panel sizes to its content.
   */
  scroll?: boolean;
}) {
  return (
    <section
      className="flex min-h-0 flex-col"
      data-testid="view-panel"
      data-component-id={view.component_id}
    >
      <header className="border-b border-border-subtle px-6 py-4">
        <h2 className="font-serif text-lg text-text-primary">{view.title}</h2>
      </header>
      <div
        className={
          scroll ? "min-h-0 flex-1 overflow-y-auto px-6 py-6" : "px-6 py-6"
        }
      >
        <ViewComponentHost
          componentId={view.component_id}
          payload={view.params}
        />
      </div>
    </section>
  );
}
