import { useCallback, useRef, useState } from "react";
import type { GoalResponse } from "../types/goals";
import type {
  RecurrenceScope,
  SlotUpdateRequest,
  TaskSummaryOut,
  TimeBlockOut,
} from "../types/planner";
import { Button, IconButton, useAnchoredPanel, useOutsidePress } from "../ui";
import type { AnchorBox } from "../ui";
import { useDeleteSlot } from "../hooks/usePlannerSlots";
import { localDate, timePart, timeRangeOf } from "../lib/plannerSlots";
import { isRunning } from "../lib/slotStatus";
import { CancelBlockPopover } from "./CancelBlockPopover";
import { RecurrenceScopeDialog } from "./RecurrenceScopeDialog";
import { SlotFormFields } from "./SlotFormFields";
import { BLOCK_TYPES, useSlotForm } from "../hooks/useSlotForm";

interface SlotEditorProps {
  block: TimeBlockOut;
  anchorRect: { top: number; bottom?: number; left: number; width: number };
  tasks: TaskSummaryOut[];
  goals: GoalResponse[];
  otherLinkedIds?: Set<string>;
  /**
   * Reads the anchor's live rectangle so the editor follows a scrolled or
   * resized grid. Without it the editor stays where `anchorRect` put it.
   */
  getAnchorRect?: () => AnchorBox | null;
  onUpdate: (id: string, data: SlotUpdateRequest) => void | Promise<void>;
  onClose: () => void;
  /**
   * Called with the press that dismissed the editor, before `onClose`, so the
   * host can tell a press on its own block from a press elsewhere.
   */
  onOutsidePress?: (event?: PointerEvent) => void;
}

const EDITOR_WIDTH_MIN = 260;
const EDITOR_WIDTH_MAX = 400;

/**
 * The block's only editor. It owns the time/title edit (a silent plan edit —
 * saving writes a slot update, never a cancel) and the block's cancel control,
 * which opens the compact reason popover. Completion is the block's tick in the
 * grid, not a control here. Delete removes the slot outright for any status:
 * the one way to clear a mislogged focus session.
 */
export function SlotEditor({
  block,
  anchorRect,
  tasks,
  goals,
  otherLinkedIds,
  getAnchorRect,
  onUpdate,
  onClose,
  onOutsidePress,
}: SlotEditorProps) {
  const scopeResolveRef = useRef<
    ((scope: RecurrenceScope | null) => void) | null
  >(null);
  const [scopeOpen, setScopeOpen] = useState(false);
  const [scopeAction, setScopeAction] = useState<"edit" | "delete">("edit");
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const { deleteSlot, isDeleting } = useDeleteSlot();
  const [cancelAnchor, setCancelAnchor] = useState<{
    x: number;
    y: number;
  } | null>(null);
  const cancelOpen = cancelAnchor !== null;
  const cancelButtonRef = useRef<HTMLButtonElement>(null);

  const askScope = useCallback(
    (action: "edit" | "delete") =>
      new Promise<RecurrenceScope | null>((resolve) => {
        scopeResolveRef.current = resolve;
        setScopeAction(action);
        setScopeOpen(true);
      }),
    [],
  );
  const requestScope = useCallback(() => askScope("edit"), [askScope]);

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

  const getAnchor = useCallback(
    () => getAnchorRect?.() ?? anchorRect,
    [getAnchorRect, anchorRect],
  );
  const { ref, style: positionStyle } = useAnchoredPanel<HTMLDivElement>({
    getAnchor,
    // A day-view block spans the whole grid; the editor keeps a form's width.
    width: Math.min(
      Math.max(anchorRect.width, EDITOR_WIDTH_MIN),
      EDITOR_WIDTH_MAX,
    ),
    // The popover layer (the ui Popover's z-50), so a dialog it opens — the
    // repeat scope, the cancel popover — portals after it and stacks on top.
    zIndex: 50,
  });

  // Any press outside closes the editor, in the capture phase so a grid that
  // stops or cancels pointerdown cannot keep it open. While the scope dialog
  // or the cancel popover is up they own dismissal (both are portalled).
  useOutsidePress({
    insideRefs: [ref],
    onDismiss: (event) => {
      onOutsidePress?.(event);
      onClose();
    },
    enabled: !scopeOpen && !cancelOpen,
  });

  function openCancel() {
    const rect = cancelButtonRef.current?.getBoundingClientRect();
    if (!rect) return;
    setCancelAnchor({ x: rect.left, y: rect.bottom + 4 });
  }

  async function handleDelete() {
    setDeleteError(null);
    let scope: RecurrenceScope = "this";
    if (block.series_id) {
      const chosen = await askScope("delete");
      if (chosen === null) return; // cancelled — keep the editor open
      scope = chosen;
    }
    try {
      await deleteSlot(block, scope);
      onClose();
    } catch {
      setDeleteError("Couldn't delete the slot. Try again.");
    }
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
            <p className="text-body-sm font-medium text-text-primary">
              {running ? block.title : "Edit slot"}
            </p>
            <p className="text-xs text-text-dim">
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

        {deleteError && (
          <p role="alert" className="mt-2 text-xs text-accent-red">
            {deleteError}
          </p>
        )}

        {/* The actions stay pinned to the panel's visible bottom: a long form
            scrolls inside the panel, Save and Delete never scroll away. */}
        <div
          data-testid="slot-editor-actions"
          className="sticky -bottom-3 -mx-3 -mb-3 mt-3 flex items-center justify-between gap-2 border-t border-border-subtle bg-bg-card px-3 py-2"
        >
          <div className="flex items-center gap-1">
            <Button
              type="button"
              size="sm"
              variant="danger"
              disabled={isDeleting}
              onClick={handleDelete}
            >
              Delete
            </Button>
            {block.status === "planned" && (
              <Button
                ref={cancelButtonRef}
                type="button"
                size="sm"
                variant="ghost"
                onClick={openCancel}
              >
                Cancel slot
              </Button>
            )}
          </div>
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
        action={scopeAction}
        occurrenceDate={localDate(block.starts_at) ?? ""}
        occurrenceTime={timePart(block.starts_at)}
        onSelect={(scope) => settleScope(scope)}
        onClose={() => settleScope(null)}
      />
    </div>
  );
}
