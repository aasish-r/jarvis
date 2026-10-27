import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  MOBILE_QUERY,
  WIDE_QUERY,
  useIsMobileLayout,
  useIsWideLayout,
  useMediaQuery,
} from "../../hooks/useMediaQuery";

type ChangeListener = (event: MediaQueryListEvent) => void;

const originalMatchMedia = window.matchMedia;

function mockMatchMedia(initialMatches: boolean) {
  const listeners = new Set<ChangeListener>();
  const queryList = {
    matches: initialMatches,
    media: "",
    onchange: null,
    addEventListener: vi.fn((_type: string, listener: ChangeListener) => {
      listeners.add(listener);
    }),
    removeEventListener: vi.fn((_type: string, listener: ChangeListener) => {
      listeners.delete(listener);
    }),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  };
  const matchMedia = vi.fn((query: string) => {
    queryList.media = query;
    return queryList;
  });
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: matchMedia,
  });

  return {
    matchMedia,
    listeners,
    removeEventListener: queryList.removeEventListener,
    /** Flip the query's match and notify every subscribed listener. */
    change(matches: boolean) {
      queryList.matches = matches;
      act(() => {
        for (const listener of listeners) {
          listener({ matches, media: queryList.media } as MediaQueryListEvent);
        }
      });
    },
  };
}

function withoutMatchMedia() {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: undefined,
  });
}

afterEach(() => {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: originalMatchMedia,
  });
});

describe("useMediaQuery", () => {
  it("reports the query's initial match", () => {
    const media = mockMatchMedia(true);
    const { result } = renderHook(() => useMediaQuery(MOBILE_QUERY));

    expect(media.matchMedia).toHaveBeenCalledWith(MOBILE_QUERY);
    expect(result.current).toBe(true);
  });

  it("updates when the query starts or stops matching", () => {
    const media = mockMatchMedia(false);
    const { result } = renderHook(() => useMediaQuery(MOBILE_QUERY));

    expect(result.current).toBe(false);

    media.change(true);
    expect(result.current).toBe(true);

    media.change(false);
    expect(result.current).toBe(false);
  });

  it("removes its change listener on unmount", () => {
    const media = mockMatchMedia(false);
    const { unmount } = renderHook(() => useMediaQuery(MOBILE_QUERY));

    expect(media.listeners.size).toBe(1);

    unmount();

    expect(media.removeEventListener).toHaveBeenCalledWith(
      "change",
      expect.any(Function),
    );
    expect(media.listeners.size).toBe(0);
  });

  it("falls back to the caller's default without matchMedia", () => {
    withoutMatchMedia();

    expect(renderHook(() => useMediaQuery(MOBILE_QUERY)).result.current).toBe(
      false,
    );
    expect(
      renderHook(() => useMediaQuery(WIDE_QUERY, true)).result.current,
    ).toBe(true);
  });

  it("keeps the layout fallbacks: mobile off, wide on", () => {
    withoutMatchMedia();

    expect(renderHook(() => useIsMobileLayout()).result.current).toBe(false);
    expect(renderHook(() => useIsWideLayout()).result.current).toBe(true);
  });
});
