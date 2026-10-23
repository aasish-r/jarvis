import type { ViewReference } from "../types/conversation";
import { ViewComponentHost } from "../viewComponents";

export function ViewPanel({
  view,
  scroll = true,
  fill = false,
}: {
  view: ViewReference;
  /**
   * When true (the standalone single-view host) the panel fills its parent and
   * scrolls its own body. When stacked inside a PanelSet the set owns scrolling
   * and the panel sizes to its content.
   */
  scroll?: boolean;
  /**
   * A fill view owns the full Pane height: no generic title header, no shared
   * padded body, and the component scrolls itself. The Panel Set gives it the
   * available space and puts no scroll wrapper around it.
   */
  fill?: boolean;
}) {
  return (
    <section
      className={
        fill ? "flex min-h-0 flex-1 flex-col" : "flex min-h-0 flex-col"
      }
      data-testid="view-panel"
      data-component-id={view.component_id}
      data-fill={fill ? "true" : undefined}
    >
      {fill ? (
        <div className="flex min-h-0 flex-1 flex-col">
          <ViewComponentHost
            componentId={view.component_id}
            payload={view.params}
          />
        </div>
      ) : (
        <>
          <header className="border-b border-border-subtle px-6 py-4">
            <h2 className="font-serif text-lg text-text-primary">
              {view.title}
            </h2>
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
        </>
      )}
    </section>
  );
}
