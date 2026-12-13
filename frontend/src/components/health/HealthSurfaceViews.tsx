import { ViewComponentHost } from "../../viewComponents";
import { useToast, Button, Card } from "../../ui";
import type { SurfaceItem } from "../../hooks/useHealthSurfaceStub";

/**
 * Views the owner added to Health from a Pane ("Add to Health", #576). Only
 * self-fetching views can be added (today the Weight trend), so each renders
 * here with the same component the Pane used. "Remove from Health" takes it off
 * and offers Undo.
 */
export function HealthSurfaceViews({
  items,
  onRemove,
  onRestore,
}: {
  items: SurfaceItem[];
  onRemove: (id: string) => Promise<void>;
  onRestore: (item: SurfaceItem) => Promise<unknown>;
}) {
  const toast = useToast();
  if (items.length === 0) return null;
  const remove = async (item: SurfaceItem) => {
    try {
      await onRemove(item.id);
      toast({
        message: "Removed from Health.",
        actionLabel: "Undo",
        onAction: () => void onRestore(item),
      });
    } catch {
      toast({
        tone: "danger",
        message: "Couldn’t remove it. It is still on Health.",
      });
    }
  };
  return (
    <>
      {items.map((item) => (
        <Card key={item.id} as="section" aria-label="Added view">
          <div className="flex justify-end">
            <Button variant="text" size="sm" onClick={() => void remove(item)}>
              Remove from Health
            </Button>
          </div>
          <ViewComponentHost componentId={item.view_id} payload={item.props} />
        </Card>
      ))}
    </>
  );
}
