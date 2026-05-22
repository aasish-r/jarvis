import { useEffect, useRef, useState } from "react";
import type { ReactNode, RefObject } from "react";

export interface ClickToEditRenderEditArgs<T> {
  draft: T;
  setDraft: (v: T) => void;
  inputRef: RefObject<HTMLInputElement | HTMLButtonElement | null>;
  commit: () => void;
  cancel: () => void;
}

interface Props<T> {
  /** Current committed value owned by parent. */
  value: T;
  /** Parent-owned single-active flag (only one field edits at a time). */
  active: boolean;
  /** Called when display button is clicked; parent flips `active` true. */
  onActivate: () => void;
  /** Called when edit is dismissed without commit (Escape, blur w/o change). */
  onCancel: () => void;
  /** Called when Enter pressed or blur with change; parent flips `active` false. */
  onCommit: (newValue: T) => Promise<void> | void;
  /** Render the value in display (read-only) mode. */
  renderDisplay: (value: T) => ReactNode;
  /** Render the input control in edit mode. */
  renderEdit: (args: ClickToEditRenderEditArgs<T>) => ReactNode;
  /** Optional class merged onto the display button. */
  className?: string;
}

const displayBaseClass =
  "text-left w-full cursor-text border-b border-dashed border-transparent hover:border-border-subtle";

interface EditPaneProps<T> {
  value: T;
  onCancel: () => void;
  onCommit: (newValue: T) => Promise<void> | void;
  renderEdit: (args: ClickToEditRenderEditArgs<T>) => ReactNode;
}

function EditPane<T>({
  value,
  onCancel,
  onCommit,
  renderEdit,
}: EditPaneProps<T>) {
  const [draft, setDraft] = useState<T>(value);
  const inputRef = useRef<HTMLInputElement | HTMLButtonElement | null>(null);

  useEffect(() => {
    if (inputRef.current) inputRef.current.focus();
  }, []);

  function commit() {
    if (draft !== value) {
      void onCommit(draft);
    } else {
      onCancel();
    }
  }

  function cancel() {
    onCancel();
  }

  return <>{renderEdit({ draft, setDraft, inputRef, commit, cancel })}</>;
}

export function ClickToEditField<T>({
  value,
  active,
  onActivate,
  onCancel,
  onCommit,
  renderDisplay,
  renderEdit,
  className = "",
}: Props<T>) {
  if (!active) {
    return (
      <button
        type="button"
        onClick={onActivate}
        className={`${displayBaseClass} ${className}`}
      >
        {renderDisplay(value)}
      </button>
    );
  }

  return (
    <EditPane
      value={value}
      onCancel={onCancel}
      onCommit={onCommit}
      renderEdit={renderEdit}
    />
  );
}
