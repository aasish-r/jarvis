// An amount as a person types it, read on the device: for a figure asked for, or one changed by hand.
import { findAmounts } from "masking";

/** "52k", "₹52,000", "1.2 lakh", "3-5k", "3000 to 5000". Null when it isn't one amount or one range. */
export function readAmount(text: string): { value: number | [number, number]; currency?: string } | null {
  const t = text.trim();
  if (!t) return null;
  const parts = t.split(/\s*(?:\bto\b|–|—)\s*/i);
  if (parts.length === 2) {
    const a = readAmount(parts[0] as string);
    const b = readAmount(parts[1] as string);
    if (a && b && typeof a.value === "number" && typeof b.value === "number") {
      // "3 to 5k": the unit on the second figure covers the first.
      const unit = /\d\s*k\b/i.test(parts[1] ?? "") ? 1000 : /lakh|lac/i.test(parts[1] ?? "") ? 100_000 : 1;
      const lo = /^\D*[\d.,]+\D*$/.test(parts[0] ?? "") && a.value * unit <= b.value ? a.value * unit : a.value;
      return { value: [Math.min(lo, b.value), Math.max(lo, b.value)], currency: a.currency ?? b.currency };
    }
  }
  const found = findAmounts(t);
  if (found.length !== 1) return null;
  const f = found[0];
  if (!f) return null;
  return { value: f.value, currency: f.currency };
}
