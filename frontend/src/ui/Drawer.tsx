import type { ReactNode } from "react";
import { cn } from "./cn";
import { IconButton } from "./IconButton";

interface Props {
  open: boolean;
  onClose: () => void;
  title?: ReactNode;
  children: ReactNode;
  className?: string;
  testId?: string;
}

export function Drawer({
  open,
  onClose,
  title,
  children,
  className,
  testId,
}: Props) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-40 flex justify-end" role="presentation">
      <div
        className="absolute inset-0 bg-scrim"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside
        role="complementary"
        aria-label={typeof title === "string" ? title : undefined}
        data-testid={testId}
        className={cn(
          "relative flex w-full max-w-[440px] flex-col border-l border-border-default bg-bg-rail shadow-floating",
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
