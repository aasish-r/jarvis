import {
  useCallback,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { apiErrorOf } from "../api/errors";

/** How long a shown value stays on screen (#547 AC3). */
export const REVEAL_MS = 30_000;

/*
 * The one shown secret, app-wide (#547 AC2): showing a private fact in Settings
 * or a tried format in the bell hides whichever was shown before. Only its key
 * lives here; the value stays in the showing component's own state, never in
 * the query cache or browser storage (AC8).
 */
let shownKey: string | null = null;
const listeners = new Set<() => void>();

function setShown(key: string | null) {
  if (shownKey === key) return;
  shownKey = key;
  for (const listener of [...listeners]) listener();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function shownSnapshot() {
  return shownKey;
}

let pageHidesWired = false;

/** Leaving the page or switching tab hides the shown value (AC3). */
function wirePageHides() {
  if (pageHidesWired || typeof document === "undefined") return;
  pageHidesWired = true;
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") setShown(null);
  });
  window.addEventListener("pagehide", () => setShown(null));
}

/** Hide whatever is shown. */
export function hideRevealedSecret() {
  setShown(null);
}

export interface RevealedSecret<T> {
  /** The loaded value while this key is the shown one, else null. */
  value: T | null;
  /** This key is shown (its value may still be loading). */
  shown: boolean;
  loading: boolean;
  /** The last load failed and a retry may work; cleared by the next `show` or a hide. */
  failed: boolean;
  /** The server has nothing to show for this key (404): a retry will not help. */
  gone: boolean;
  show: () => Promise<void>;
  hide: () => void;
  toggle: () => void;
}

/**
 * Show one secret on tap (#547): `load` runs on every `show`, the value is held
 * only while this key is the shown one, and it is dropped from memory as soon as
 * anything hides it: Hide, another secret shown, 30 s, a tab switch, leaving
 * the page, or unmounting.
 */
export function useRevealedSecret<T>(
  key: string,
  load: () => Promise<T>,
): RevealedSecret<T> {
  const current = useSyncExternalStore(subscribe, shownSnapshot, shownSnapshot);
  const isShown = current === key;
  const [value, setValue] = useState<T | null>(null);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const [gone, setGone] = useState(false);
  const loadRef = useRef(load);
  const request = useRef(0);

  useEffect(() => {
    loadRef.current = load;
  }, [load]);

  useEffect(wirePageHides, []);

  // Drop the value from memory the moment this key stops being the shown one.
  useEffect(
    () =>
      subscribe(() => {
        if (shownKey !== key && shownKey !== null) {
          // Another secret is shown: this row's old answer, value or error, goes.
          request.current += 1;
          setValue(null);
          setLoading(false);
          setFailed(false);
          setGone(false);
        } else if (shownKey !== key) {
          request.current += 1;
          setValue(null);
          setLoading(false);
        }
      }),
    [key],
  );

  // The 30 s start when the value is on screen, not when Show was tapped.
  const onScreen = isShown && value !== null;
  useEffect(() => {
    if (!onScreen) return;
    const timer = setTimeout(() => {
      if (shownKey === key) setShown(null);
    }, REVEAL_MS);
    return () => clearTimeout(timer);
  }, [onScreen, key]);

  useEffect(
    () => () => {
      if (shownKey === key) setShown(null);
    },
    [key],
  );

  const show = useCallback(async () => {
    setShown(key);
    const id = ++request.current;
    setFailed(false);
    setGone(false);
    setLoading(true);
    try {
      const result = await loadRef.current();
      if (id === request.current && shownKey === key) setValue(result);
    } catch (error) {
      if (id === request.current) {
        if (apiErrorOf(error).status === 404) setGone(true);
        else setFailed(true);
        if (shownKey === key) setShown(null);
      }
    } finally {
      if (id === request.current) setLoading(false);
    }
  }, [key]);

  const hide = useCallback(() => {
    if (shownKey === key) setShown(null);
  }, [key]);

  const toggle = useCallback(() => {
    if (shownKey === key) setShown(null);
    else void show();
  }, [key, show]);

  return {
    value: isShown ? value : null,
    shown: isShown,
    loading: isShown && loading,
    failed,
    gone,
    show,
    hide,
    toggle,
  };
}
