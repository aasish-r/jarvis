import { Fragment } from "react";
import type { ViewReference } from "../types/conversation";
import { Divider } from "../ui";
import { ViewPanel } from "./ViewPanel";

/**
 * Hosts the Side Panel's Panel Set: the ordered, deduped View References the
 * Assistant is showing for the current line of thought. Sections stack in
 * order and share one scroll region; there is no history, pinning, or chips.
 */
export function PanelSet({ views }: { views: ViewReference[] }) {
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
