import {
  useCallback,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type RefObject,
} from "react";

/** Viewport rectangle of the thing a floating panel hangs off. */
export interface AnchorBox {
  top: number;
  /** Defaults to `top` (a point anchor, e.g. a cursor). */
  bottom?: number;
  left: number;
  width?: number;
}

export interface PlaceAnchoredInput {
  anchor: AnchorBox;
  /** The panel's natural size: its content height, never its clipped height. */
  panel: { width: number; height: number };
  viewport: { width: number; height: number };
  /** Space kept free at every viewport edge. */
  margin?: number;
  /** Space between the anchor and the panel. */
  gap?: number;
}

export interface AnchoredPlacement {
  top: number;
  left: number;
  /** The tallest the panel may be; beyond it the panel scrolls inside. */
  maxHeight: number;
  placement: "below" | "above" | "clamped";
}

/** A side shorter than this is not worth using; overlay the anchor instead. */
const MIN_USEFUL_HEIGHT = 200;

/**
 * Where a floating panel goes next to its anchor. Below when it fits, else
 * above when it fits there, else on the roomier side capped to that room (the
 * panel scrolls inside). When neither side has useful room (an anchor that
 * fills the screen) the panel sits inside the viewport over the anchor.
 * Horizontally the panel is always pulled back inside the viewport.
 */
export function placeAnchored(input: PlaceAnchoredInput): AnchoredPlacement {
  return keepInsideViewport(
    placeBesideAnchor(input),
    input.panel.height,
    input.viewport.height,
    input.margin ?? 8,
  );
}

/**
 * Every placement ends inside the viewport, whatever the anchor does: a slot
 * scrolled off the bottom would otherwise measure its "room above" to its
 * off-screen top and push the panel past the edge (staging, 2026-12-16).
 */
function keepInsideViewport(
  placed: AnchoredPlacement,
  panelHeight: number,
  viewportHeight: number,
  margin: number,
): AnchoredPlacement {
  const floor = viewportHeight - margin;
  const top = Math.max(
    margin,
    Math.min(placed.top, floor - Math.min(panelHeight, placed.maxHeight)),
  );
  const maxHeight = Math.max(0, Math.min(placed.maxHeight, floor - top));
  return { ...placed, top, maxHeight };
}

function placeBesideAnchor({
  anchor,
  panel,
  viewport,
  margin = 8,
  gap = 4,
}: PlaceAnchoredInput): AnchoredPlacement {
  const anchorBottom = anchor.bottom ?? anchor.top;
  const spaceBelow = viewport.height - anchorBottom - gap - margin;
  const spaceAbove = anchor.top - gap - margin;
  const width = Math.min(panel.width, viewport.width - margin * 2);
  const left = Math.max(
    margin,
    Math.min(anchor.left, viewport.width - width - margin),
  );

  if (panel.height <= spaceBelow) {
    return {
      top: anchorBottom + gap,
      left,
      maxHeight: spaceBelow,
      placement: "below",
    };
  }
  if (panel.height <= spaceAbove) {
    return {
      top: anchor.top - gap - panel.height,
      left,
      maxHeight: spaceAbove,
      placement: "above",
    };
  }
  const roomier = Math.max(spaceBelow, spaceAbove);
  if (roomier >= Math.min(panel.height, MIN_USEFUL_HEIGHT)) {
    if (spaceBelow >= spaceAbove) {
      return {
        top: anchorBottom + gap,
        left,
        maxHeight: spaceBelow,
        placement: "below",
      };
    }
    return {
      top: margin,
      left,
      maxHeight: spaceAbove,
      placement: "above",
    };
  }
  const maxHeight = Math.max(0, viewport.height - margin * 2);
  const height = Math.min(panel.height, maxHeight);
  return {
    top: Math.max(
      margin,
      Math.min(anchor.top, viewport.height - margin - height),
    ),
    left,
    maxHeight,
    placement: "clamped",
  };
}

function styleOf(
  placed: AnchoredPlacement,
  width: number,
  zIndex?: number,
): CSSProperties {
  return {
    top: placed.top,
    left: placed.left,
    width,
    maxHeight: placed.maxHeight,
    ...(zIndex !== undefined ? { zIndex } : {}),
  };
}

function sameStyle(a: CSSProperties, b: CSSProperties): boolean {
  const left = a as Record<string, unknown>;
  const right = b as Record<string, unknown>;
  const keys = new Set([...Object.keys(left), ...Object.keys(right)]);
  for (const key of keys) {
    if (left[key] !== right[key]) return false;
  }
  return true;
}

interface UseAnchoredPanelOptions {
  /**
   * Current anchor box, read on every re-position so a scrolled or resized
   * page is followed. `null` keeps the previous placement.
   */
  getAnchor: () => AnchorBox | null;
  /** Panel width in px. */
  width: number;
  zIndex?: number;
}

/**
 * Keeps a `position: fixed` panel next to its anchor. It measures the panel's
 * natural content height (`scrollHeight`, which is not clipped by the max-height
 * this hook sets), places it with {@link placeAnchored}, and repeats whenever
 * the panel's content resizes, the window resizes or any ancestor scrolls.
 */
export function useAnchoredPanel<T extends HTMLElement>({
  getAnchor,
  width,
  zIndex,
}: UseAnchoredPanelOptions): {
  ref: RefObject<T | null>;
  style: CSSProperties;
} {
  const ref = useRef<T | null>(null);
  const getAnchorRef = useRef(getAnchor);
  useLayoutEffect(() => {
    getAnchorRef.current = getAnchor;
  });

  const [style, setStyle] = useState<CSSProperties>(() => {
    const anchor = getAnchor();
    if (!anchor) return { width, zIndex };
    const placed = placeAnchored({
      anchor,
      panel: { width, height: 0 },
      viewport: { width: window.innerWidth, height: window.innerHeight },
    });
    return styleOf(placed, width, zIndex);
  });

  const reposition = useCallback(() => {
    const panel = ref.current;
    const anchor = getAnchorRef.current();
    if (!panel || !anchor) return;
    // scrollHeight is the content height even when max-height clips the box;
    // add the border so it is the panel's full natural height. jsdom reports 0.
    const border = panel.offsetHeight - panel.clientHeight;
    const natural = panel.scrollHeight + Math.max(0, border);
    if (natural === 0) return;
    const placed = placeAnchored({
      anchor,
      panel: { width, height: natural },
      viewport: { width: window.innerWidth, height: window.innerHeight },
    });
    const next = styleOf(placed, width, zIndex);
    setStyle((prev) => (sameStyle(prev, next) ? prev : next));
  }, [width, zIndex]);

  useLayoutEffect(() => {
    reposition();
    const panel = ref.current;
    const observer =
      typeof ResizeObserver === "undefined"
        ? null
        : new ResizeObserver(() => reposition());
    if (panel && observer) {
      observer.observe(panel);
      // Content that grows only changes the panel's own box when it is not
      // already capped, so watch the children too.
      Array.from(panel.children).forEach((child) => observer.observe(child));
    }
    window.addEventListener("resize", reposition);
    // Capture: scroll does not bubble, and the grid scrolls inside the page.
    window.addEventListener("scroll", reposition, true);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", reposition);
      window.removeEventListener("scroll", reposition, true);
    };
  }, [reposition]);

  return { ref, style };
}
