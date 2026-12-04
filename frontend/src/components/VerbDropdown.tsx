// Pattern: WAI-ARIA disclosure navigation (not the `menu` role, which is for
// application menus). The entry stays a link (click goes to its default page;
// hover opens the list) and says whether its list is open; its pages stay
// links. ArrowDown opens the list and moves focus into it, arrows/Home/End move
// between pages, Escape closes it and returns focus to the entry (#560).
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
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
  const listId = useId();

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
    const els = panelRef.current?.querySelectorAll<HTMLElement>("a");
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
      panelRef.current?.querySelectorAll<HTMLElement>("a") ?? [],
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
        aria-expanded={items.length > 0 ? open : undefined}
        aria-controls={open && items.length > 0 ? listId : undefined}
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
        role="presentation"
        width={160}
        onMouseEnter={handleEnter}
        onMouseLeave={handleLeave}
      >
        <div
          id={listId}
          role="group"
          aria-label={label}
          onKeyDown={onMenuKeyDown}
        >
          {items.map((item) => (
            <Link
              key={item.path}
              to={item.path}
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
