// Bring items in from mail, files or a calendar without doubling anything or undoing the person's own word.
import { num } from "./dates.ts";
import { spanOf } from "./occur.ts";
import type { Item, When } from "./types.ts";

/** What the source says, as opposed to what the person decided (`id`, `of`, `yes`, `flex`, `hue`). */
const FROM_SOURCE = ["title", "when", "hours", "amount", "have", "pay", "basis"] as const;

/** When the source said it. A balance counts from the day it was read. */
function saidOn(i: Item): number {
  const span = spanOf(i);
  if (i.have && span) return num(span.from);
  return i.basis ? num(i.basis.on) : Number.NEGATIVE_INFINITY;
}

/** A newer reading of a rhythm keeps what the person already moved or skipped. */
function keepMoves(old: When, fresh: When): When {
  if (!old || !fresh || !("rule" in old) || !("rule" in fresh)) return fresh;
  const { moved, skip } = old.rule;
  return { rule: { ...fresh.rule, ...(moved ? { moved } : {}), ...(skip ? { skip } : {}) } };
}

const same = (x: Item, y: Item) =>
  x.title === y.title &&
  JSON.stringify(x.when) === JSON.stringify(y.when) &&
  JSON.stringify(x.amount) === JSON.stringify(y.amount) &&
  !!x.have === !!y.have;

/**
 * Add `incoming` to `items`. Something read before (same `basis.ref`) is updated in place rather than
 * added again, unless the person has made it their own: an item with no basis, or a basis of kind "said",
 * is never overwritten (a screen that lets the person edit an imported item should set its basis kind to
 * "said" and keep the ref). An older reading never replaces a newer one, so a balance is always the
 * newest reading of that account; give balances a ref per account. Without a ref, an exact copy is
 * skipped. New ids that collide are renamed, and `of` links among the incoming items follow the rename.
 * Neither list is changed.
 */
export function merge(items: Item[], incoming: Item[]): Item[] {
  const out = items.slice();
  const ids = new Set(items.map((i) => i.id));
  const byRef = new Map<string, number>();
  out.forEach((i, n) => {
    if (i.basis?.ref && !byRef.has(i.basis.ref)) byRef.set(i.basis.ref, n);
  });
  const theirIds = new Set(incoming.map((i) => i.id));
  const rename = new Map<string, string>();
  const added: number[] = [];

  for (const x of incoming) {
    const ref = x.basis?.ref;
    const at = ref ? byRef.get(ref) : out.findIndex((e) => same(e, x));
    if (at != null && at >= 0) {
      const e = out[at] as Item;
      rename.set(x.id, e.id);
      if (!e.basis || e.basis.kind === "said" || saidOn(x) < saidOn(e)) continue;
      const next: Item = { ...e };
      for (const k of FROM_SOURCE) delete next[k];
      for (const k of FROM_SOURCE) if (x[k] !== undefined) Object.assign(next, { [k]: x[k] });
      next.when = keepMoves(e.when, x.when);
      out[at] = next;
      continue;
    }
    let id = x.id;
    for (let n = 2; ids.has(id); n++) id = `${x.id}-${n}`;
    ids.add(id);
    rename.set(x.id, id);
    if (ref) byRef.set(ref, out.length);
    added.push(out.length);
    out.push({ ...x, id });
  }
  for (const n of added) {
    const i = out[n] as Item;
    if (i.of && theirIds.has(i.of)) out[n] = { ...i, of: rename.get(i.of) ?? i.of };
  }
  return out;
}
