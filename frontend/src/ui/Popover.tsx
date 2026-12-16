import {
  useLayoutEffect,
  useRef,
  type ButtonHTMLAttributes,
  type ReactNode,
  type RefObject,
} from "react";
import { createPortal } from "react-dom";
import { cn } from "./cn";
import { placeAnchored, type AnchorBox } from "./anchoredPlacement";
import { useOutsidePress } from "./useOutsidePress";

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

    function place() {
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

      let anchor: AnchorBox;
      let gap = 4;
      if (typeof x === "number" && typeof y === "number") {
        anchor = { top: y, left: x };
        gap = 0;
      } else if (rect) {
        anchor = {
          top: rect.top,
          bottom: rect.bottom,
          left: align === "end" ? rect.right - panelWidth : rect.left,
        };
      } else {
        return;
      }

      // scrollHeight is the content height even while max-height clips the box.
      const border = panel.offsetHeight - panel.clientHeight;
      const placed = placeAnchored({
        anchor,
        panel: {
          width: panelWidth,
          height: panel.scrollHeight + Math.max(0, border),
        },
        viewport: { width: window.innerWidth, height: window.innerHeight },
        gap,
      });
      panel.style.left = `${placed.left}px`;
      panel.style.top = `${placed.top}px`;
      panel.style.maxHeight = `${placed.maxHeight}px`;
    }

    place();
    const observer =
      typeof ResizeObserver === "undefined"
        ? null
        : new ResizeObserver(() => place());
    if (observer) {
      observer.observe(panel);
      Array.from(panel.children).forEach((child) => observer.observe(child));
    }
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [open, align, width, anchorRef, x, y, panelRef]);

  useOutsidePress({
    insideRefs: [panelRef, anchorRef ?? { current: null }],
    onDismiss: onClose,
    enabled: open,
  });

  if (!open) return null;

  return createPortal(
    <div
      ref={panelRef}
      role={role}
      style={{ position: "fixed" }}
      onMouseEnter={onMouseEnter}
      onMouseLeave={onMouseLeave}
      className={cn(
        "z-50 min-w-0 overflow-y-auto max-w-[calc(100vw-1rem)] break-words rounded-lg border border-border-menu bg-bg-menu [overflow-wrap:anywhere] shadow-floating outline-none",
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
    <div className="px-3 py-1 text-body-sm font-semibold text-text-muted">
      {children}
    </div>
  );
}
