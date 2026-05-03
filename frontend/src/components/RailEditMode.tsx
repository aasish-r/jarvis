import { getWidgetDef } from "../widgets/registry";

interface Props {
  enabledWidgets: string[];
  availableWidgets: string[];
  onReorder: (widgets: string[]) => void;
  onRemove: (widgetId: string) => void;
  onAdd: (widgetId: string) => void;
  onDone: () => void;
}

export function RailEditMode({
  enabledWidgets,
  availableWidgets,
  onReorder,
  onRemove,
  onAdd,
  onDone,
}: Props) {
  function moveUp(index: number) {
    if (index === 0) return;
    const next = [...enabledWidgets];
    [next[index - 1], next[index]] = [next[index], next[index - 1]];
    onReorder(next);
  }

  function moveDown(index: number) {
    if (index === enabledWidgets.length - 1) return;
    const next = [...enabledWidgets];
    [next[index], next[index + 1]] = [next[index + 1], next[index]];
    onReorder(next);
  }

  return (
    <div>
      <div className="flex items-center justify-between mb-4">
        <p className="font-sans text-sm font-medium text-text-primary">
          Your widgets
        </p>
        <button
          onClick={onDone}
          className="text-xs text-accent-gold hover:underline"
        >
          Done
        </button>
      </div>

      <div className="space-y-1 mb-6">
        {enabledWidgets.map((id, i) => {
          const def = getWidgetDef(id);
          if (!def) return null;
          return (
            <div
              key={id}
              className="flex items-center justify-between py-1.5 px-2 rounded hover:bg-bg-chip"
              tabIndex={0}
              role="listitem"
              aria-grabbed={false}
              onKeyDown={(e) => {
                if (e.key === "ArrowUp") {
                  e.preventDefault();
                  moveUp(i);
                }
                if (e.key === "ArrowDown") {
                  e.preventDefault();
                  moveDown(i);
                }
              }}
            >
              <div className="flex items-center gap-2">
                <span className="text-text-disabled" aria-hidden="true">
                  ⋮⋮
                </span>
                <span
                  className="text-xs text-text-secondary"
                  aria-label={`${def.name}, position ${i + 1} of ${enabledWidgets.length}`}
                >
                  {def.name}
                </span>
              </div>
              <button
                onClick={() => onRemove(id)}
                className="text-text-dim hover:text-accent-red text-sm"
                aria-label={`Remove ${def.name}`}
              >
                −
              </button>
            </div>
          );
        })}
      </div>

      {availableWidgets.length > 0 && (
        <>
          <div className="border-t border-border-subtle pt-4 mb-2">
            <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-2">
              Available
            </p>
          </div>
          <div className="space-y-1">
            {availableWidgets.map((id) => {
              const def = getWidgetDef(id);
              if (!def) return null;
              return (
                <button
                  key={id}
                  onClick={() => onAdd(id)}
                  className="flex items-center gap-2 w-full text-left py-1.5 px-2 rounded hover:bg-bg-chip"
                >
                  <span className="text-accent-gold text-sm">+</span>
                  <span className="text-xs text-text-secondary">
                    {def.name}
                  </span>
                </button>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
