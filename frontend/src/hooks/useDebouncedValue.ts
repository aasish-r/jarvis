import { useEffect, useState } from "react";

/**
 * Trails `value` by `delayMs`, resetting the timer on every change. Used to
 * keep a fast-changing input (like the task search box) from firing a request
 * per keystroke while the URL still updates immediately.
 */
export function useDebouncedValue<T>(value: T, delayMs = 250): T {
  const [debounced, setDebounced] = useState(value);

  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(timer);
  }, [value, delayMs]);

  return debounced;
}
