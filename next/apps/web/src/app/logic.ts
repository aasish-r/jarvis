// The app's small decisions, kept pure so they can be tested: a mistake here loses an edit, paints two wants
// the same colour, or reads a file as the wrong kind.
import { HUES, type Hue, type Item, type Verdict } from "days";

/** New wants get the colour fewest of the others have, so neighbours rarely match. */
export function withHues(fresh: Item[], items: readonly Item[]): Item[] {
  const used = new Map<Hue, number>(HUES.map((h) => [h, 0]));
  for (const i of items) if (i.hue) used.set(i.hue, (used.get(i.hue) ?? 0) + 1);
  return fresh.map((i) => {
    if (i.hue || i.of != null || i.have || i.hours === 0) return i;
    const hue = [...used].sort((a, b) => a[1] - b[1])[0]?.[0] ?? "teal";
    used.set(hue, (used.get(hue) ?? 0) + 1);
    return { ...i, hue };
  });
}

/** What changed here since `base`, laid over what the keep sent back. Last edit on this device wins. */
export function rebase(base: Item[], now: Item[], got: Item[]): Item[] {
  if (base === now) return got;
  const before = new Map(base.map((i) => [i.id, i]));
  const here = new Set(now.map((i) => i.id));
  const out = new Map(got.map((i) => [i.id, i]));
  for (const i of now) if (before.get(i.id) !== i) out.set(i.id, i);
  for (const i of base) if (!here.has(i.id)) out.delete(i.id);
  return [...out.values()];
}

/** Does trying this show anything worth deciding on: something moves, something is lost, or it has a price. */
export const costs = (v: Verdict) =>
  v.moved.length > 0 || v.lost.length > 0 || v.weeks.clash.length > 0 || v.money != null;

/** Which kind of file this is, from its first few lines. */
export function sniff(text: string): "ics" | "mbox" | "eml" | "csv" {
  const head = text.slice(0, 4000);
  if (/BEGIN:VCALENDAR/i.test(head)) return "ics";
  if (/^From \S+.*\d{4}\s*$/m.test(head.slice(0, 400))) return "mbox";
  if (/^(received|from|subject|date|mime-version|return-path|delivered-to|message-id):/im.test(head)) return "eml";
  return "csv";
}
