import {
  useEffect,
  useLayoutEffect,
  useRef,
  type ButtonHTMLAttributes,
  type ReactNode,
  type RefObject,
} from "react";
import { createPortal } from "react-dom";
import { cn } from "./cn";

interface PopoverProps {
  open: boolean;
  onClose: () => void;
  anchorRef: RefObject<HTMLElement | null>;
  align?: "start" | "end";
  width?: number | "anchor";
  role?: string;
  className?: string;
  children: ReactNode;
}

export function Popover({
  open,
  onClose,
  anchorRef,
  align = "start",
  width = "anchor",
  role = "menu",
  className,
  children,
}: PopoverProps) {
  const panelRef = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    if (!open) return;
    const anchor = anchorRef.current;
    const panel = panelRef.current;
    if (!anchor || !panel) return;
    const rect = anchor.getBoundingClientRect();
    const panelWidth = typeof width === "number" ? width : rect.width;
    const left = Math.max(
      8,
      Math.min(
        align === "end" ? rect.right - panelWidth : rect.left,
        window.innerWidth - panelWidth - 8,
      ),
    );
    let top = rect.bottom + 4;
    if (top + panel.offsetHeight > window.innerHeight - 8) {
      top = Math.max(8, rect.top - panel.offsetHeight - 4);
    }
    panel.style.top = `${top}px`;
    panel.style.left = `${left}px`;
    panel.style.width = `${panelWidth}px`;
  }, [open, align, width, anchorRef]);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: MouseEvent) {
      const target = event.target as Node;
      if (
        panelRef.current?.contains(target) ||
        anchorRef.current?.contains(target)
      ) {
        return;
      }
      onClose();
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open, onClose, anchorRef]);

  if (!open) return null;

  return createPortal(
    <div
      ref={panelRef}
      role={role}
      style={{ position: "fixed" }}
      className={cn(
        "z-50 rounded-md border border-border-default bg-bg-card py-1 shadow-floating outline-none",
        className,
      )}
    >
      {children}
    </div>,
    document.body,
  );
}

interface MenuItemProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  danger?: boolean;
  active?: boolean;
}

export function MenuItem({
  danger = false,
  active = false,
  className,
  children,
  type = "button",
  ...rest
}: MenuItemProps) {
  return (
    <button
      type={type}
      role="menuitem"
      className={cn(
        "flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs transition-colors hover:bg-bg-chip disabled:cursor-not-allowed disabled:opacity-50",
        danger
          ? "text-accent-red"
          : active
            ? "font-medium text-text-primary"
            : "text-text-secondary",
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
}

export function MenuSeparator() {
  return <div role="separator" className="my-1 border-t border-border-subtle" />;
}

export function MenuLabel({ children }: { children: ReactNode }) {
  return (
    <div className="px-3 py-1 text-micro font-medium uppercase tracking-label text-text-dim">
      {children}
    </div>
  );
}
