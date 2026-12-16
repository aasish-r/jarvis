import { useRef, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import { cn } from "./cn";
import { Heading, SectionLabel } from "./Text";
import { IconButton } from "./IconButton";
import { useDialogFocus } from "./useDialogFocus";

const SIZES = {
  sm: "max-w-[400px]",
  md: "max-w-[480px]",
  lg: "max-w-[560px]",
  // Wide record surfaces (e.g. a note detail with a body and a comment
  // thread); content still reads at a comfortable line length inside.
  xl: "max-w-[720px]",
} as const;

export type ModalSize = keyof typeof SIZES;

interface Props {
  open: boolean;
  onClose: () => void;
  title?: ReactNode;
  eyebrow?: ReactNode;
  size?: ModalSize;
  children: ReactNode;
  footer?: ReactNode;
  closeOnBackdrop?: boolean;
  showClose?: boolean;
  ariaLabel?: string;
  className?: string;
  initialFocusRef?: RefObject<HTMLElement | null>;
}

export function Modal({
  open,
  onClose,
  title,
  eyebrow,
  size = "md",
  children,
  footer,
  closeOnBackdrop = true,
  showClose = true,
  ariaLabel,
  className,
  initialFocusRef,
}: Props) {
  const panelRef = useRef<HTMLDivElement>(null);
  useDialogFocus(open, panelRef, onClose, initialFocusRef);

  if (!open) return null;

  return createPortal(
    <div
      data-overlay-layer
      className="fixed inset-0 z-50 flex items-center justify-center bg-scrim px-4 py-4"
      onMouseDown={(event) => {
        if (closeOnBackdrop && event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label={
          ariaLabel ?? (typeof title === "string" ? title : undefined)
        }
        tabIndex={-1}
        className={cn(
          "flex max-h-[calc(100dvh-2rem)] w-full flex-col rounded-lg border border-border-menu bg-bg-menu shadow-floating outline-none",
          SIZES[size],
          className,
        )}
      >
        {(title || showClose) && (
          <div className="flex shrink-0 items-start justify-between gap-4 border-b border-border-subtle px-5 py-4">
            <div className="min-w-0">
              {eyebrow ? (
                <SectionLabel className="mb-1">{eyebrow}</SectionLabel>
              ) : null}
              {title ? <Heading variant="section">{title}</Heading> : null}
            </div>
            {showClose ? (
              <IconButton label="Close" onClick={onClose}>
                ✕
              </IconButton>
            ) : null}
          </div>
        )}
        <div
          data-modal-body
          className="min-h-0 flex-1 overflow-y-auto px-5 py-4"
        >
          {children}
        </div>
        {footer ? (
          <div className="flex shrink-0 justify-end gap-2 border-t border-border-subtle px-5 py-4">
            {footer}
          </div>
        ) : null}
      </div>
    </div>,
    document.body,
  );
}
