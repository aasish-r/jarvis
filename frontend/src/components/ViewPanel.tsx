import type { ViewReference } from "../types/conversation";
import { Drawer } from "../ui";
import { ViewComponentHost } from "../viewComponents";

export function ViewPanel({
  view,
  onClose,
}: {
  view: ViewReference;
  onClose: () => void;
}) {
  return (
    <Drawer open onClose={onClose} title={view.title} testId="view-panel">
      <ViewComponentHost componentId={view.component_id} payload={view.params} />
    </Drawer>
  );
}
