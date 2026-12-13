import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useNavigate } from "react-router-dom";
import { Button, MenuItem, MenuSeparator, Popover } from "../ui";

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
  }, [open]);

  // Popover calls this on Escape and on a click outside. Focus goes back to
  // the name here, in the same call: a separate keydown listener would be
  // removed by the closing re-render before it ran, leaving focus on <body>.
  function close() {
    setOpen(false);
    anchorRef.current?.focus();
  }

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
      <Button
        ref={anchorRef}
        variant="quiet"
        size="sm"
        onClick={() => setOpen((current) => !current)}
        aria-haspopup="menu"
        aria-expanded={open}
      >
        {userName} ▾
      </Button>
      <Popover
        open={open}
        onClose={close}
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
