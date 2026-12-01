import { Fragment } from "react";
import type { ViewReference } from "../types/conversation";
import { Divider } from "../ui";
import { getViewComponent } from "../viewComponents/registry";
import { ViewPanel } from "./ViewPanel";

/**
 * Hosts the Side Panel's Panel Set: the ordered, deduped View References the
 * Assistant is showing for the current line of thought. Sections stack in
 * order and share one scroll region; there is no history, pinning, or chips.
 * A stacked section is as tall as its content and never shrinks, so a set
 * taller than the Pane scrolls rather than overlapping its sections.
 *
 * A `fill` view (the whiteboard) is the exception: it comes first, owns the
 * available height and scrolls itself. Anything else in the set stacks below
 * it in its own scroll region, capped so the fill view always keeps most of
 * the Pane.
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
        <StackedViews views={views} />
      </div>
    );
  }

  const fillView = views[fillIndex];
  const others = views.filter((_, index) => index !== fillIndex);

  return (
    <div className="flex min-h-0 flex-1 flex-col" data-testid="panel-set">
      <ViewPanel view={fillView} fill />
      {others.length > 0 ? (
        <div
          className="flex max-h-[40%] shrink-0 flex-col overflow-y-auto"
          data-testid="panel-set-below-fill"
        >
          <Divider />
          <StackedViews views={others} />
        </div>
      ) : null}
    </div>
  );
}

function StackedViews({ views }: { views: ViewReference[] }) {
  return views.map((view, index) => (
    <Fragment key={view.component_id}>
      {index > 0 && <Divider />}
      <ViewPanel view={view} />
    </Fragment>
  ));
}
