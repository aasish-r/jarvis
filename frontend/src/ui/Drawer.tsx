import { useRef, type ReactNode } from "react";
import { cn } from "./cn";
import { IconButton } from "./IconButton";
import { useDialogFocus } from "./useDialogFocus";

interface Props {
  open: boolean;
  onClose: () => void;
  title?: ReactNode;
  /** Accessible name when `title` isn't a plain string. */
  ariaLabel?: string;
  children: ReactNode;
  className?: string;
  testId?: string;
}

/**
 * A right-anchored modal panel. It is a dialog like `Modal` — focus moves in
 * and is trapped, Escape closes, focus returns on close — just shaped for a
 * record or settings surface rather than a short question.
 */
export function Drawer(props: Props) {
  if (!props.open) return null;
  return <DrawerPanel {...props} />;
}

function DrawerPanel({
  onClose,
  title,
  ariaLabel,
  children,
  className,
  testId,
}: Props) {
  const panelRef = useRef<HTMLElement>(null);
  useDialogFocus(true, panelRef, onClose);

  return (
    <div className="fixed inset-0 z-40 flex justify-end" role="presentation">
      <div
        data-testid="drawer-scrim"
        className="absolute inset-0 bg-scrim"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label={
          ariaLabel ?? (typeof title === "string" ? title : undefined)
        }
        tabIndex={-1}
        data-testid={testId}
        className={cn(
          "relative flex w-full max-w-[440px] flex-col border-l border-border-default bg-bg-rail shadow-floating outline-none",
          className,
        )}
      >
        {title ? (
          <div className="flex items-center justify-between border-b border-border-subtle px-5 py-4">
            <h2 className="font-serif text-lg text-text-primary">{title}</h2>
            <IconButton label="Close drawer" onClick={onClose}>
              ✕
            </IconButton>
          </div>
        ) : null}
        <div className="min-h-0 flex-1 overflow-y-auto p-5">{children}</div>
      </aside>
    </div>
  );
}
