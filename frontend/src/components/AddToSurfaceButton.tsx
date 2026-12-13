import { useSurface } from "../hooks/useSurface";
import { isAddableView, SURFACE_META } from "../lib/surfaces";
import type { SurfaceName } from "../types/settings";
import type { ViewReference } from "../types/conversation";
import { Button } from "../ui";

/**
 * "Add to Home" (or "Add to Health") on a Pane header (#573). It renders only
 * for views that fetch their own data and are not already on the surface, so
 * any other view has no button. The toast offers Undo; there is no confirmation.
 */
export function AddToSurfaceButton({
  surface,
  view,
}: {
  surface: SurfaceName;
  view: ViewReference;
}) {
  // Other views have no button, and need none of the settings machinery.
  if (!isAddableView(view.component_id)) return null;
  return <AddButton surface={surface} view={view} />;
}

function AddButton({
  surface,
  view,
}: {
  surface: SurfaceName;
  view: ViewReference;
}) {
  const { add, has, loading } = useSurface(surface);
  if (loading || has(view.component_id)) return null;
  return (
    <Button
      variant="ghost"
      size="sm"
      onClick={() =>
        void add({ view_id: view.component_id, title: view.title })
      }
    >
      Add to {SURFACE_META[surface].label}
    </Button>
  );
}
