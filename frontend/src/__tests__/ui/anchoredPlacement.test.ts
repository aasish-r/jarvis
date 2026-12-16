import { describe, expect, it } from "vitest";
import { placeAnchored } from "../../ui";

const viewport = { width: 1000, height: 800 };

describe("placeAnchored", () => {
  it("opens below the anchor when the panel fits", () => {
    const placed = placeAnchored({
      anchor: { top: 100, bottom: 148, left: 200 },
      panel: { width: 280, height: 300 },
      viewport,
    });
    expect(placed).toMatchObject({ placement: "below", top: 152, left: 200 });
    expect(placed.maxHeight).toBe(800 - 148 - 4 - 8);
  });

  it("flips above when it does not fit below but fits above", () => {
    const placed = placeAnchored({
      anchor: { top: 700, bottom: 748, left: 200 },
      panel: { width: 280, height: 400 },
      viewport,
    });
    expect(placed.placement).toBe("above");
    // The panel's bottom edge sits a gap above the anchor's top.
    expect(placed.top + 400).toBe(700 - 4);
  });

  it("caps the height on the roomier side and scrolls inside when neither side fits", () => {
    const placed = placeAnchored({
      anchor: { top: 450, bottom: 498, left: 200 },
      panel: { width: 280, height: 900 },
      viewport,
    });
    expect(placed.placement).toBe("above");
    expect(placed.top).toBe(8);
    expect(placed.maxHeight).toBe(450 - 4 - 8);
  });

  it("sits inside the viewport over a screen-filling anchor", () => {
    const placed = placeAnchored({
      anchor: { top: 20, bottom: 790, left: 200 },
      panel: { width: 280, height: 500 },
      viewport,
    });
    expect(placed.placement).toBe("clamped");
    expect(placed.maxHeight).toBe(792 - placed.top);
    expect(placed.top).toBeGreaterThanOrEqual(8);
    expect(placed.top + 500).toBeLessThanOrEqual(792);
  });

  it("pulls the panel back inside the right edge", () => {
    const placed = placeAnchored({
      anchor: { top: 100, bottom: 148, left: 900 },
      panel: { width: 280, height: 100 },
      viewport,
    });
    expect(placed.left).toBe(1000 - 280 - 8);
  });

  it("keeps the left margin for an anchor off the left edge", () => {
    const placed = placeAnchored({
      anchor: { top: 100, left: -50 },
      panel: { width: 280, height: 100 },
      viewport,
    });
    expect(placed.left).toBe(8);
  });

  it("treats a point anchor (no bottom) as zero height", () => {
    const placed = placeAnchored({
      anchor: { top: 100, left: 10 },
      panel: { width: 100, height: 100 },
      viewport,
      gap: 0,
    });
    expect(placed).toMatchObject({ placement: "below", top: 100 });
  });
});

describe("placeAnchored keeps every placement inside the viewport", () => {
  it("a slot scrolled below the screen never pushes the panel past the bottom edge", () => {
    // Staging 2026-12-16: block at y 879 in an 800px viewport, 708px editor.
    const placed = placeAnchored({
      anchor: { top: 879, bottom: 927, left: 400, width: 300 },
      panel: { width: 400, height: 708 },
      viewport: { width: 1280, height: 800 },
    });
    expect(placed.top).toBeGreaterThanOrEqual(8);
    expect(placed.top + Math.min(708, placed.maxHeight)).toBeLessThanOrEqual(
      792,
    );
  });

  it("a slot scrolled above the screen keeps the panel below the top edge", () => {
    const placed = placeAnchored({
      anchor: { top: -300, bottom: -250, left: 400, width: 300 },
      panel: { width: 400, height: 500 },
      viewport: { width: 1280, height: 800 },
    });
    expect(placed.top).toBeGreaterThanOrEqual(8);
    expect(placed.top + Math.min(500, placed.maxHeight)).toBeLessThanOrEqual(
      792,
    );
  });
});
