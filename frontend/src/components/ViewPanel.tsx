import type { ViewReference } from "../types/conversation";
import { ViewComponentHost } from "../viewComponents";
import { AddToSurfaceButton } from "./AddToSurfaceButton";
import { isAddableView } from "../lib/surfaces";
import { Text } from "../ui";
import type { SurfaceName } from "../types/settings";

/**
 * The page a Pane's one "Add to …" button adds to: Health when the owner opened
 * the Pane from Health (#576), Home everywhere else (#573). The Pane lives at
 * `/`, so a reference chip opened on another page carries that page along as
 * router state (`paneFrom`, set in AssistantConversation).
 */
function surfaceForPage(): SurfaceName {
  const from = (window.history.state as { usr?: { paneFrom?: unknown } } | null)
    ?.usr?.paneFrom;
  const page = typeof from === "string" ? from : window.location.pathname;
  return page.startsWith("/health") ? "health" : "home";
}

/**
 * One section of the Panel Set. A panel takes one of two layouts, and the
 * Panel Set decides which:
 *
 * - **Stacked** (default): the panel is exactly as tall as its content and never
 *   shrinks. The Panel Set owns the one scroll region, so a tall set scrolls
 *   instead of squeezing its sections. A squeezed section would let its content
 *   paint over the section below it (the day calendar's hour grid drawn across
 *   the Goal list).
 * - **Fill**: the panel owns the height the Panel Set gives it, draws no generic
 *   title header, and the component scrolls itself (the whiteboard).
 */
export function ViewPanel({
  view,
  fill = false,
}: {
  view: ViewReference;
  fill?: boolean;
}) {
  if (fill) {
    return (
      <section
        className="flex min-h-0 flex-1 flex-col"
        data-testid="view-panel"
        data-component-id={view.component_id}
        data-fill="true"
      >
        {isAddableView(view.component_id) ? (
          <header className="flex min-h-11 shrink-0 items-center justify-between gap-3 border-b border-border-subtle px-6">
            <Text as="h2" variant="body-strong">
              {view.title}
            </Text>
            <AddToSurfaceButton surface={surfaceForPage()} view={view} />
          </header>
        ) : null}
        <ViewComponentHost
          componentId={view.component_id}
          payload={view.params}
        />
      </section>
    );
  }

  return (
    <section
      className="flex shrink-0 flex-col"
      data-testid="view-panel"
      data-component-id={view.component_id}
    >
      <header className="flex items-center justify-between gap-3 border-b border-border-subtle px-6 py-4">
        <h2 className="text-lg text-text-primary">{view.title}</h2>
        <AddToSurfaceButton surface={surfaceForPage()} view={view} />
      </header>
      <div className="px-6 py-6">
        <ViewComponentHost
          componentId={view.component_id}
          payload={view.params}
        />
      </div>
    </section>
  );
}
