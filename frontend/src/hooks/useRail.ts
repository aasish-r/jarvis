import { useCallback, useEffect, useRef, useState } from "react";

const STORAGE_KEY = "jarvis.railOpen";

function readStored(): boolean {
  try {
    return window.localStorage.getItem(STORAGE_KEY) !== "false";
  } catch {
    return true;
  }
}

function writeStored(open: boolean) {
  try {
    window.localStorage.setItem(STORAGE_KEY, String(open));
  } catch {
    // Storage can be blocked; the rail then just forgets on reload.
  }
}

/**
 * The one owner of whether the Conversation rail is open. On the desktop
 * layout the choice is remembered in `localStorage` (open by default), so a
 * reload or a move between pages keeps the rail where the owner left it. Below
 * `md` the rail is a Drawer: it starts closed and is not remembered, so a
 * phone never boots with a Drawer over the page.
 */
export function useRail(isMobileLayout: boolean) {
  const [railOpen, setRailOpenState] = useState(() =>
    isMobileLayout ? false : readStored(),
  );
  const mobileRef = useRef(isMobileLayout);
  useEffect(() => {
    mobileRef.current = isMobileLayout;
  }, [isMobileLayout]);

  const setRailOpen = useCallback((open: boolean) => {
    setRailOpenState(open);
    if (!mobileRef.current) writeStored(open);
  }, []);
  const toggleRail = useCallback(
    () => setRailOpen(!railOpen),
    [railOpen, setRailOpen],
  );

  return { railOpen, setRailOpen, toggleRail };
}

/**
 * Ctrl+. toggles the rail from anywhere, including while typing in the message
 * box (the key is not a character the box would insert).
 */
export function useRailShortcut(toggle: () => void) {
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (
        event.ctrlKey &&
        !event.altKey &&
        !event.metaKey &&
        event.key === "."
      ) {
        event.preventDefault();
        toggle();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [toggle]);
}
