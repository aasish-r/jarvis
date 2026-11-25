import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  hideRevealedSecret,
  REVEAL_MS,
  useRevealedSecret,
} from "../../hooks/useRevealedSecret";

const PAN = "ABCDE1234F"; // pragma: allowlist secret

afterEach(() => {
  act(() => hideRevealedSecret());
  vi.useRealTimers();
});

function reveal(key: string, value: string) {
  const load = vi.fn().mockResolvedValue(value);
  const hook = renderHook(() => useRevealedSecret(key, load));
  return { ...hook, load };
}

describe("useRevealedSecret (#547)", () => {
  it("loads on show and drops the value on hide (AC1, AC3)", async () => {
    const { result, load } = reveal("pan", PAN);
    expect(result.current.value).toBeNull();
    expect(load).not.toHaveBeenCalled();

    await act(() => result.current.show());
    expect(result.current).toMatchObject({ shown: true, value: PAN });

    act(() => result.current.hide());
    expect(result.current).toMatchObject({ shown: false, value: null });
  });

  it("loads again on every show: nothing is cached", async () => {
    const { result, load } = reveal("pan", PAN);
    await act(() => result.current.show());
    act(() => result.current.hide());
    await act(() => result.current.show());
    expect(load).toHaveBeenCalledTimes(2);
  });

  it("shows one secret at a time, app-wide (AC2)", async () => {
    const fact = reveal("memory:pan", PAN);
    const tried = reveal("tried:cas_pan_upper", PAN);

    await act(() => fact.result.current.show());
    await act(() => tried.result.current.show());

    expect(fact.result.current).toMatchObject({ shown: false, value: null });
    expect(tried.result.current).toMatchObject({ shown: true, value: PAN });
  });

  it("hides after 30 seconds (AC3)", async () => {
    vi.useFakeTimers();
    const { result } = reveal("pan", PAN);
    await act(() => result.current.show());

    act(() => vi.advanceTimersByTime(REVEAL_MS - 1));
    expect(result.current.value).toBe(PAN);
    act(() => vi.advanceTimersByTime(1));
    expect(result.current).toMatchObject({ shown: false, value: null });
  });

  it("hides when the tab is hidden or the page is left (AC3)", async () => {
    const { result } = reveal("pan", PAN);
    await act(() => result.current.show());

    const visibility = vi
      .spyOn(document, "visibilityState", "get")
      .mockReturnValue("hidden");
    act(() => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(result.current.value).toBeNull();
    visibility.mockRestore();

    await act(() => result.current.show());
    act(() => {
      window.dispatchEvent(new Event("pagehide"));
    });
    expect(result.current.value).toBeNull();
  });

  it("hides when the showing row unmounts", async () => {
    const fact = reveal("pan", PAN);
    const other = renderHook(() =>
      useRevealedSecret("mobile", vi.fn().mockResolvedValue("x")),
    );
    await act(() => fact.result.current.show());
    fact.unmount();
    // Nothing is left shown for another row to inherit.
    expect(other.result.current.shown).toBe(false);
  });

  it("reports a failed load and shows nothing", async () => {
    const load = vi.fn().mockRejectedValue(new Error("network"));
    const { result } = renderHook(() => useRevealedSecret("pan", load));
    await act(() => result.current.show());
    expect(result.current).toMatchObject({
      shown: false,
      value: null,
      failed: true,
    });
  });

  it("starts the 30 seconds when the value arrives, not on tap (AC3)", async () => {
    vi.useFakeTimers();
    let resolve: (value: string) => void = () => {};
    const load = vi.fn(() => new Promise<string>((done) => (resolve = done)));
    const { result } = renderHook(() => useRevealedSecret("pan", load));
    act(() => {
      void result.current.show();
    });
    act(() => vi.advanceTimersByTime(20_000)); // a slow network
    await act(async () => resolve(PAN));
    act(() => vi.advanceTimersByTime(REVEAL_MS - 1));
    expect(result.current.value).toBe(PAN);
    act(() => vi.advanceTimersByTime(1));
    expect(result.current.value).toBeNull();
  });

  it("marks a 404 as gone, not as a failure to retry", async () => {
    const load = vi.fn().mockRejectedValue({
      response: { status: 404, data: { detail: "Memory not found" } },
    });
    const { result } = renderHook(() => useRevealedSecret("pan", load));
    await act(() => result.current.show());
    expect(result.current).toMatchObject({ gone: true, failed: false });
  });

  it("clears an old failure once another secret is shown", async () => {
    const broken = renderHook(() =>
      useRevealedSecret("dob", vi.fn().mockRejectedValue(new Error("blip"))),
    );
    const pan = reveal("pan", PAN);
    await act(() => broken.result.current.show());
    expect(broken.result.current.failed).toBe(true);
    await act(() => pan.result.current.show());
    expect(broken.result.current.failed).toBe(false);
  });

  it("never writes the value to browser storage (AC8)", async () => {
    const { result } = reveal("pan", PAN);
    await act(() => result.current.show());
    const stored = [
      ...Object.values({ ...localStorage }),
      ...Object.values({ ...sessionStorage }),
    ].join("\n");
    expect(stored).not.toContain(PAN);
  });
});
