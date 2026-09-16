import { useCallback, useEffect, useRef, useState } from "react";
import type { GoalResponse } from "../types/goals";
import type {
  RecurrenceScope,
  SlotUpdateRequest,
  TaskSummaryOut,
  TimeBlockOut,
} from "../types/planner";
import { Button, IconButton } from "../ui";
import { RecurrenceScopeDialog } from "./RecurrenceScopeDialog";
import { SlotFormFields } from "./SlotFormFields";
import {
  EDIT_BLOCK_TYPES,
  computeEditorPosition,
  formatTime,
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
  onDelete: (id: string, scope?: RecurrenceScope) => void;
  onClose: () => void;
}

export function SlotEditor({
  block,
  anchorRect,
  tasks,
  goals,
  otherLinkedIds,
  onUpdate,
  onDelete,
  onClose,
}: SlotEditorProps) {
  const scopeResolveRef = useRef<
    ((scope: RecurrenceScope | null) => void) | null
  >(null);
  const [scopeOpen, setScopeOpen] = useState(false);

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

  // Click-outside handler
  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (scopeOpen) return; // the scope dialog owns the click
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
  }, [onClose, ref, scopeOpen]);

  // Close on Escape
  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  const handleDelete = () => {
    onDelete(block.id);
    onClose();
  };

  return (
    <div
      ref={ref}
      className="fixed min-w-[240px] overflow-y-auto overscroll-contain rounded-lg border border-border-default bg-bg-card p-3 shadow-floating"
      style={positionStyle}
      role="dialog"
      aria-label="Edit slot"
    >
      <form onSubmit={form.handleSubmit}>
        <div className="mb-3 flex items-center justify-between">
          <div>
            <p className="text-label font-medium text-text-primary">
              Edit slot
            </p>
            <p className="text-tiny text-text-dim">
              {formatTime(block.starts_at)} -{" "}
              {formatTime(block.ends_at ?? block.starts_at)}
            </p>
          </div>
          <IconButton label="Close slot editor" onClick={onClose}>
            ×
          </IconButton>
        </div>

        <SlotFormFields
          form={form}
          blockTypeOptions={EDIT_BLOCK_TYPES}
          blockTypeControl="select"
          showTaskPicker
          goals={goals}
          otherLinkedIds={otherLinkedIds}
        />

        <div className="mt-3 flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={handleDelete}
            className="rounded border border-border-default px-2 py-1.5 text-label text-accent-red hover:border-accent-red"
          >
            Delete slot
          </button>
          <Button type="submit" variant="gold" size="sm">
            Save changes
          </Button>
        </div>
      </form>

      <RecurrenceScopeDialog
        open={scopeOpen}
        action="edit"
        occurrenceDate={block.starts_at.slice(0, 10)}
        occurrenceTime={formatTime(block.starts_at)}
        onSelect={(scope) => settleScope(scope)}
        onClose={() => settleScope(null)}
      />
    </div>
  );
}
