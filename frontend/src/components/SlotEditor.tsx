import { useCallback, useEffect, useRef, useState } from "react";
import type { GoalResponse } from "../types/goals";
import type {
  RecurrenceScope,
  SlotUpdateRequest,
  TaskSummaryOut,
  TimeBlockOut,
} from "../types/planner";
import { Button, IconButton } from "../ui";
import { localDate, timePart, timeRangeOf } from "../lib/plannerSlots";
import { isRunning } from "../lib/slotStatus";
import { CancelBlockPopover } from "./CancelBlockPopover";
import { RecurrenceScopeDialog } from "./RecurrenceScopeDialog";
import { SlotFormFields } from "./SlotFormFields";
import {
  BLOCK_TYPES,
  computeEditorPosition,
  useSlotForm,
  useViewportClamp,
} from "../hooks/useSlotForm";

interface SlotEditorProps {
  block: TimeBlockOut;
  anchorRect: { top: number; bottom?: number; left: number; width: number };
  tasks: TaskSummaryOut[];
  goals: GoalResponse[];
  otherLinkedIds?: Set<string>;
  onUpdate: (id: string, data: SlotUpdateRequest) => void | Promise<void>;
  onClose: () => void;
}

/**
 * The block's only editor. It owns the time/title edit (a silent plan edit —
 * saving writes a slot update, never a cancel) and the block's cancel control,
 * which opens the compact reason popover. Completion is the block's tick in the
 * grid, not a control here.
 */
export function SlotEditor({
  block,
  anchorRect,
  tasks,
  goals,
  otherLinkedIds,
  onUpdate,
  onClose,
}: SlotEditorProps) {
  const scopeResolveRef = useRef<
    ((scope: RecurrenceScope | null) => void) | null
  >(null);
  const [scopeOpen, setScopeOpen] = useState(false);
  const [cancelAnchor, setCancelAnchor] = useState<{
    x: number;
    y: number;
  } | null>(null);
  const cancelOpen = cancelAnchor !== null;
  const cancelButtonRef = useRef<HTMLButtonElement>(null);

  const requestScope = useCallback(
    () =>
      new Promise<RecurrenceScope | null>((resolve) => {
        scopeResolveRef.current = resolve;
        setScopeOpen(true);
      }),
    [],
  );

  const settleScope = useCallback((scope: RecurrenceScope | null) => {
    setScopeOpen(false);
    const resolve = scopeResolveRef.current;
    scopeResolveRef.current = null;
    resolve?.(scope);
  }, []);

  const form = useSlotForm({
    mode: "edit",
    tasks,
    block,
    onUpdate,
    requestScope: block.series_id ? requestScope : undefined,
    onClose,
  });

  const initialTop =
    anchorRect.bottom === undefined ? anchorRect.top : anchorRect.bottom + 4;
  const computePosition = useCallback(
    (contentRect: DOMRect) =>
      computeEditorPosition(contentRect, anchorRect, window.innerHeight),
    [anchorRect],
  );
  const { ref, style: positionStyle } = useViewportClamp<HTMLDivElement>(
    {
      top: initialTop,
      left: anchorRect.left,
      width: Math.max(anchorRect.width, 260),
      maxHeight: `calc(100vh - ${initialTop}px - 1rem)`,
      zIndex: 9999,
    },
    computePosition,
  );

  // Click-outside handler. While the cancel popover is open it owns dismissal:
  // clicking inside it is outside this element's DOM because it is portalled.
  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (scopeOpen) return; // the scope dialog owns the click
      if (cancelOpen) return; // the cancel popover owns the click
      const target = e.target as Element | null;
      // A portaled modal (the repeat editor) is outside this element's DOM but
      // still belongs to the editor; don't close on clicks inside it.
      if (target?.closest('[aria-modal="true"]')) return;
      if (ref.current && !ref.current.contains(e.target as Node)) {
        onClose();
      }
    }
    // Delay listener attachment to avoid immediate close from the same click
    const timer = setTimeout(() => {
      document.addEventListener("mousedown", handleClickOutside);
    }, 0);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, [onClose, ref, scopeOpen, cancelOpen]);

  // Close on Escape, except while the cancel popover is open: it handles its
  // own Escape dismissal and the editor stays where it is.
  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if (scopeOpen || cancelOpen) return;
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [onClose, scopeOpen, cancelOpen]);

  function openCancel() {
    const rect = cancelButtonRef.current?.getBoundingClientRect();
    if (!rect) return;
    setCancelAnchor({ x: rect.left, y: rect.bottom + 4 });
  }

  const running = isRunning(block);

  return (
    <div
      ref={ref}
      className="fixed min-w-[240px] overflow-y-auto overscroll-contain rounded-lg border border-border-default bg-bg-card p-3 shadow-floating"
      style={positionStyle}
      role="dialog"
      aria-label={running ? "Focus session" : "Edit slot"}
    >
      <form onSubmit={form.handleSubmit}>
        <div className="mb-3 flex items-center justify-between">
          <div>
            <p className="text-label font-medium text-text-primary">
              {running ? block.title : "Edit slot"}
            </p>
            <p className="text-tiny text-text-dim">
              {running
                ? `Started ${timePart(block.starts_at)} · running`
                : timeRangeOf(block)}
            </p>
          </div>
          <IconButton label="Close slot editor" onClick={onClose}>
            ×
          </IconButton>
        </div>

        <SlotFormFields
          form={form}
          blockTypeOptions={BLOCK_TYPES}
          blockTypeControl="select"
          showTaskPicker
          goals={goals}
          otherLinkedIds={otherLinkedIds}
        />

        <div className="mt-3 flex items-center justify-between gap-2">
          {block.status === "planned" ? (
            <Button
              ref={cancelButtonRef}
              type="button"
              size="sm"
              variant="ghost"
              onClick={openCancel}
            >
              Cancel slot
            </Button>
          ) : (
            <span />
          )}
          <Button type="submit" variant="gold" size="sm">
            Save changes
          </Button>
        </div>
      </form>

      {cancelOpen && cancelAnchor && (
        <CancelBlockPopover
          block={block}
          x={cancelAnchor.x}
          y={cancelAnchor.y}
          onDismiss={() => setCancelAnchor(null)}
          onCommitted={() => {
            setCancelAnchor(null);
            onClose();
          }}
        />
      )}

      <RecurrenceScopeDialog
        open={scopeOpen}
        action="edit"
        occurrenceDate={localDate(block.starts_at) ?? ""}
        occurrenceTime={timePart(block.starts_at)}
        onSelect={(scope) => settleScope(scope)}
        onClose={() => settleScope(null)}
      />
    </div>
  );
}
