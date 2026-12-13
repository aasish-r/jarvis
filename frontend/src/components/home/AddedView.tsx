import type { SurfaceEntry } from "../../types/settings";
import { ViewComponentHost } from "../../viewComponents";
import { getViewComponent } from "../../viewComponents/registry";
import { Button, Heading, cn } from "../../ui";

/**
 * A view the owner added to a surface. It shows "Remove from <surface>" on
 * hover and keyboard focus (always on touch), and removing it undoes the add.
 */
export function AddedView({
  entry,
  surfaceLabel,
  onRemove,
}: {
  entry: SurfaceEntry;
  surfaceLabel: string;
  onRemove(title: string): void;
}) {
  const def = getViewComponent(entry.view_id);
  const title = def?.title ?? entry.view_id;
  return (
    <section
      aria-label={title}
      data-testid="added-view"
      data-component-id={entry.view_id}
      className="group/pin flex flex-col px-4 py-4 md:px-8"
    >
      <div className="flex min-h-11 items-center justify-between gap-3">
        <Heading as="h2" variant="section">
          {title}
        </Heading>
        <Button
          variant="ghost"
          size="sm"
          className={cn(
            "opacity-0 transition-opacity focus-visible:opacity-100 group-focus-within/pin:opacity-100 group-hover/pin:opacity-100",
            "[@media(hover:none)]:opacity-100",
          )}
          onClick={() => onRemove(title)}
        >
          Remove from {surfaceLabel}
        </Button>
      </div>
      <div
        className={cn(
          "flex min-h-0 flex-col",
          def?.fill ? "min-h-[32rem] flex-1" : "",
        )}
      >
        <ViewComponentHost componentId={entry.view_id} payload={entry.props} />
      </div>
    </section>
  );
}
