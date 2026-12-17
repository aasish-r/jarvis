import { HUES, type Hue, type Item } from "days";

/** A want's colour. Wants typed without one get a steady colour from their id, so it never flickers. */
export function hueOf(want: Item | undefined): Hue {
  if (want?.hue) return want.hue;
  const id = want?.id ?? "";
  let h = 0;
  for (const c of id) h = (h * 31 + (c.codePointAt(0) ?? 0)) >>> 0;
  return HUES[h % HUES.length] ?? "pink";
}

export const hueClass = (hue: Hue | undefined): string => (hue ? `j-hue-${hue}` : "");
