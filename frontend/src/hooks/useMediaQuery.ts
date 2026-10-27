import { useEffect, useState } from "react";

/** Below this width (`md`) the home is one scroll region and the board is a list. */
export const MOBILE_QUERY = "(max-width: 767px)";

/** From this width the board has room for its right-hand coach column. */
export const WIDE_QUERY = "(min-width: 1024px)";

/**
 * Whether a CSS media query currently matches, re-reading it on change.
 *
 * SSR-safe: before there is a `window` (or without `matchMedia`) the hook
 * returns `fallback` and never subscribes. The optional-chained listener keeps
 * older browsers and jsdom builds without `MediaQueryList` events on the
 * initial read instead of throwing.
 */
export function useMediaQuery(query: string, fallback = false): boolean {
  const [matches, setMatches] = useState(() => {
    if (
      typeof window === "undefined" ||
      typeof window.matchMedia !== "function"
    ) {
      return fallback;
    }
    return window.matchMedia(query).matches;
  });

  useEffect(() => {
    if (
      typeof window === "undefined" ||
      typeof window.matchMedia !== "function"
    ) {
      return;
    }
    const mediaQuery = window.matchMedia(query);
    const handleChange = () => setMatches(mediaQuery.matches);
    handleChange();
    mediaQuery.addEventListener?.("change", handleChange);
    return () => mediaQuery.removeEventListener?.("change", handleChange);
  }, [query]);

  return matches;
}

/** The phone layout: no `matchMedia` means the desktop layout. */
export function useIsMobileLayout(): boolean {
  return useMediaQuery(MOBILE_QUERY, false);
}

/** The wide board (coach as a column): no `matchMedia` means wide. */
export function useIsWideLayout(): boolean {
  return useMediaQuery(WIDE_QUERY, true);
}
