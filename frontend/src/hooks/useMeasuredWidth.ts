import { useEffect, useRef, useState, type RefObject } from "react";

/**
 * The rendered width of an element, so a chart can draw at its true size
 * instead of being stretched (#576). `fallback` is used until the first
 * measurement and wherever `ResizeObserver` does not exist.
 */
export function useMeasuredWidth<T extends HTMLElement>(
  fallback = 320,
): [RefObject<T | null>, number] {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(fallback);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const read = () => {
      const measured = Math.round(el.getBoundingClientRect().width);
      if (measured > 0) setWidth(measured);
    };
    read();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(read);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  return [ref, width];
}
