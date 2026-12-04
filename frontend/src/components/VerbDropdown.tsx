// Pattern: WAI-ARIA menu button. The entry stays a link (click goes to its
// default page; hover opens the menu); ArrowDown opens the menu and moves focus
// into it, arrows/Home/End move between items, Escape closes and returns focus.
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Link } from "react-router-dom";
import { Popover } from "../ui";

interface DropdownItem {
  label: string;
  path: string;
}

interface Props {
  label: string;
  defaultPath: string;
  items: DropdownItem[];
  isActive: boolean;
}

export function VerbDropdown({ label, defaultPath, items, isActive }: Props) {
  const [open, setOpen] = useState(false);
  const timeout = useRef<ReturnType<typeof setTimeout>>(null);
  const anchorRef = useRef<HTMLAnchorElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  function handleEnter() {
    if (timeout.current) clearTimeout(timeout.current);
    setOpen(true);
  }

  function handleLeave() {
    timeout.current = setTimeout(() => setOpen(false), 150);
  }

  const pendingFocus = useRef<"first" | "last" | null>(null);

  // The popover mounts after open flips; move focus in once it exists.
  useEffect(() => {
    if (!open || !pendingFocus.current) return;
    focusItem(pendingFocus.current === "last" ? -1 : 0);
    pendingFocus.current = null;
  });

  function focusItem(index: number) {
    const els =
      panelRef.current?.querySelectorAll<HTMLElement>('[role="menuitem"]');
    if (!els?.length) return;
    els[(index + els.length) % els.length]?.focus();
  }

  function openAndFocus(last = false) {
    if (timeout.current) clearTimeout(timeout.current);
    setOpen(true);
    pendingFocus.current = last ? "last" : "first";
  }

  function close(returnFocus: boolean) {
    setOpen(false);
    if (returnFocus) anchorRef.current?.focus();
  }

  function onEntryKeyDown(e: KeyboardEvent) {
    if (items.length === 0) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      openAndFocus();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      openAndFocus(true);
    }
  }

  function onMenuKeyDown(e: KeyboardEvent) {
    const els = Array.from(
      panelRef.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ??
        [],
    );
    const i = els.indexOf(e.target as HTMLElement);
    if (e.key === "ArrowDown") focusItem(i + 1);
    else if (e.key === "ArrowUp") focusItem(i - 1);
    else if (e.key === "Home") focusItem(0);
    else if (e.key === "End") focusItem(-1);
    else if (e.key === "Escape") close(true);
    else if (e.key === "Tab") close(false);
    else return;
    if (e.key !== "Tab") e.preventDefault();
  }

  return (
    <div onMouseEnter={handleEnter} onMouseLeave={handleLeave}>
      <Link
        ref={anchorRef}
        to={defaultPath}
        aria-haspopup={items.length > 0 ? "menu" : undefined}
        aria-expanded={items.length > 0 ? open : undefined}
        onKeyDown={onEntryKeyDown}
        className={`text-xs tracking-wide transition-colors ${
          isActive
            ? "text-text-primary border-b border-text-primary pb-0.5"
            : "text-text-muted hover:text-text-primary"
        }`}
      >
        {label} {items.length > 0 && "▾"}
      </Link>
      <Popover
        open={open && items.length > 0}
        onClose={() => setOpen(false)}
        anchorRef={anchorRef}
        panelRef={panelRef}
        width={160}
        onMouseEnter={handleEnter}
        onMouseLeave={handleLeave}
      >
        {/* role=none: key handling wrapper, keeps menu > menuitem structure */}
        <div role="none" onKeyDown={onMenuKeyDown}>
          {items.map((item) => (
            <Link
              key={item.path}
              to={item.path}
              role="menuitem"
              onClick={() => setOpen(false)}
              className="block px-3 py-1.5 text-xs text-text-secondary hover:bg-bg-chip"
            >
              {item.label}
            </Link>
          ))}
        </div>
      </Popover>
    </div>
  );
}
