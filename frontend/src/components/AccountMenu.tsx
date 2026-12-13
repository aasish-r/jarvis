import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useNavigate } from "react-router-dom";
import { MenuItem, MenuSeparator, Popover } from "../ui";

/**
 * The account entries: Settings, a separator, Log out. One definition shared
 * by the desktop name menu and the mobile hamburger menu, so the two cannot
 * drift.
 */
export function AccountMenuItems({
  onLogout,
  onDone,
}: {
  onLogout: () => void;
  /** Called after an entry is chosen, so the host menu can close. */
  onDone: () => void;
}) {
  const navigate = useNavigate();
  return (
    <>
      <MenuItem
        onClick={() => {
          onDone();
          navigate("/settings");
        }}
      >
        Settings
      </MenuItem>
      <MenuSeparator />
      <MenuItem
        onClick={() => {
          onDone();
          onLogout();
        }}
      >
        Log out
      </MenuItem>
    </>
  );
}

/**
 * The desktop name menu (WAI-ARIA menu button): the name opens it, focus moves
 * to the first entry, arrows move between entries, Escape closes it and
 * returns focus to the name.
 */
export function AccountMenu({
  userName,
  onLogout,
}: {
  userName: string;
  onLogout: () => void;
}) {
  const [open, setOpen] = useState(false);
  const anchorRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    panelRef.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus();
    function onKeyDown(event: globalThis.KeyboardEvent) {
      if (event.key === "Escape") anchorRef.current?.focus();
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open]);

  function onMenuKeyDown(event: KeyboardEvent) {
    const items = Array.from(
      panelRef.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ??
        [],
    );
    const index = items.indexOf(event.target as HTMLElement);
    if (event.key === "ArrowDown") {
      items[(index + 1) % items.length]?.focus();
    } else if (event.key === "ArrowUp") {
      items[(index - 1 + items.length) % items.length]?.focus();
    } else {
      return;
    }
    event.preventDefault();
  }

  return (
    <>
      <button
        ref={anchorRef}
        type="button"
        onClick={() => setOpen((current) => !current)}
        className="inline-flex h-11 items-center rounded-md px-2 text-xs text-text-muted transition-colors hover:text-text-primary"
        aria-haspopup="menu"
        aria-expanded={open}
      >
        {userName} ▾
      </button>
      <Popover
        open={open}
        onClose={() => setOpen(false)}
        anchorRef={anchorRef}
        panelRef={panelRef}
        align="end"
        width={160}
      >
        <div onKeyDown={onMenuKeyDown}>
          <AccountMenuItems onLogout={onLogout} onDone={() => setOpen(false)} />
        </div>
      </Popover>
    </>
  );
}
