import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useDebouncedValue } from "../../hooks/useDebouncedValue";

describe("useDebouncedValue", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("trails the latest value after the delay", () => {
    const { result, rerender } = renderHook(
      ({ value }) => useDebouncedValue(value, 200),
      { initialProps: { value: "r" } },
    );
    rerender({ value: "re" });
    rerender({ value: "retro" });

    expect(result.current).toBe("r");
    act(() => {
      vi.advanceTimersByTime(250);
    });
    expect(result.current).toBe("retro");
  });
});
