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
  /** Anchor element to position against. Mutually exclusive with x/y. */
  anchorRef?: RefObject<HTMLElement | null>;
  /** Explicit viewport coordinates (e.g. cursor position). */
  x?: number;
  y?: number;
  align?: "start" | "end";
  width?: number | "anchor";
  role?: string;
  className?: string;
  /** Forwarded panel ref, e.g. to move focus into the popover on open. */
  panelRef?: RefObject<HTMLDivElement | null>;
  /** Menu-style vertical padding. Set false for form panels. */
  padded?: boolean;
  /** Hover passthrough for hover-driven menus. */
  onMouseEnter?: () => void;
  onMouseLeave?: () => void;
  children: ReactNode;
}

export function Popover({
  open,
  onClose,
  anchorRef,
  x,
  y,
  align = "start",
  width = "anchor",
  role = "menu",
  className,
  panelRef: externalRef,
  padded = true,
  onMouseEnter,
  onMouseLeave,
  children,
}: PopoverProps) {
  const internalRef = useRef<HTMLDivElement>(null);
  const panelRef = externalRef ?? internalRef;

  useLayoutEffect(() => {
    if (!open) return;
    const panel = panelRef.current;
    if (!panel) return;

    const rect = anchorRef?.current?.getBoundingClientRect();
    let panelWidth = panel.offsetWidth;
    if (typeof width === "number") {
      panelWidth = width;
      panel.style.width = `${width}px`;
    } else if (width === "anchor" && rect) {
      panelWidth = rect.width;
      panel.style.width = `${panelWidth}px`;
    }

    let left: number;
    let top: number;
    if (typeof x === "number" && typeof y === "number") {
      left = x;
      top = y;
    } else if (rect) {
      left = align === "end" ? rect.right - panelWidth : rect.left;
      top = rect.bottom + 4;
      if (top + panel.offsetHeight > window.innerHeight - 8) {
        top = Math.max(8, rect.top - panel.offsetHeight - 4);
      }
    } else {
      return;
    }

    left = Math.max(8, Math.min(left, window.innerWidth - panelWidth - 8));
    top = Math.max(
      8,
      Math.min(top, window.innerHeight - panel.offsetHeight - 8),
    );
    panel.style.left = `${left}px`;
    panel.style.top = `${top}px`;
  }, [open, align, width, anchorRef, x, y, panelRef]);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: MouseEvent) {
      const target = event.target as Node;
      if (
        panelRef.current?.contains(target) ||
        anchorRef?.current?.contains(target)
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
  }, [open, onClose, anchorRef, panelRef]);

  if (!open) return null;

  return createPortal(
    <div
      ref={panelRef}
      role={role}
      style={{ position: "fixed" }}
      onMouseEnter={onMouseEnter}
      onMouseLeave={onMouseLeave}
      className={cn(
        "z-50 min-w-0 max-w-[calc(100vw-1rem)] break-words rounded-lg border border-border-default bg-bg-edit [overflow-wrap:anywhere] shadow-floating outline-none",
        padded && "p-1.5",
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
        "flex min-h-11 w-full min-w-0 items-center gap-2 rounded-md px-3 py-1.5 text-left text-sm transition-colors hover:bg-bg-chip disabled:cursor-not-allowed disabled:opacity-50",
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
  return (
    <div role="separator" className="my-1 border-t border-border-subtle" />
  );
}

export function MenuLabel({ children }: { children: ReactNode }) {
  return (
    <div className="px-3 py-1 text-micro font-medium uppercase tracking-label text-text-dim">
      {children}
    </div>
  );
}
