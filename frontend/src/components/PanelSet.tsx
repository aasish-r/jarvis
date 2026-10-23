import { Fragment } from "react";
import type { ViewReference } from "../types/conversation";
import { Divider } from "../ui";
import { getViewComponent } from "../viewComponents/registry";
import { ViewPanel } from "./ViewPanel";

/**
 * Hosts the Side Panel's Panel Set: the ordered, deduped View References the
 * Assistant is showing for the current line of thought. Sections stack in
 * order and share one scroll region; there is no history, pinning, or chips.
 *
 * A `fill` view (the whiteboard) is the exception: it comes first, owns the
 * available height and scrolls itself, so it is not wrapped in the shared
 * scroll region. Anything else in the set still stacks below it.
 */
export function PanelSet({ views }: { views: ViewReference[] }) {
  const fillIndex = views.findIndex(
    (view) => getViewComponent(view.component_id)?.fill === true,
  );

  if (fillIndex === -1) {
    return (
      <div
        className="flex min-h-0 flex-1 flex-col overflow-y-auto"
        data-testid="panel-set"
      >
        {views.map((view, index) => (
          <Fragment key={view.component_id}>
            {index > 0 && <Divider />}
            <ViewPanel view={view} scroll={false} />
          </Fragment>
        ))}
      </div>
    );
  }

  const fillView = views[fillIndex];
  const others = views.filter((_, index) => index !== fillIndex);

  return (
    <div className="flex min-h-0 flex-1 flex-col" data-testid="panel-set">
      <ViewPanel view={fillView} scroll={false} fill />
      {others.length > 0 ? (
        <div className="min-h-0 overflow-y-auto">
          <Divider />
          {others.map((view, index) => (
            <Fragment key={view.component_id}>
              {index > 0 && <Divider />}
              <ViewPanel view={view} scroll={false} />
            </Fragment>
          ))}
        </div>
      ) : null}
    </div>
  );
}
