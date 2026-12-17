// Whatever comes out of a keep was written by someone holding its code, who may not be this person and may not be
// using this app. Every item is checked for shape before the app sees it, and anything wrong is dropped, so a bad
// record costs one item, never the page. The app's "Open a copy" can use the same check.
import { type Basis, HUES, type Item, type Rule, type When } from "days";

/** Every field an item has. Typechecking fails here if `days` gives items a field this check doesn't know. */
const FIELDS = ["id", "of", "title", "hue", "when", "hours", "flex", "yes", "amount", "have", "pay", "basis"] as const;
type Unchecked = Exclude<keyof Item, (typeof FIELDS)[number]>;
export const ALL_FIELDS_CHECKED: [Unchecked] extends [never] ? readonly (keyof Item)[] : never = FIELDS;

const MAX_ID = 200;
const MAX_TITLE = 500;
const MAX_LIST = 1000;

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const str = (v: unknown, max: number): v is string => typeof v === "string" && v.length > 0 && v.length <= max;
const finite = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
/** More than anyone's money, and small enough that sums of a full keep stay exact. */
const MAX_MONEY = 1e11;
const money = (v: unknown): v is number => finite(v) && Math.abs(v) <= MAX_MONEY;

/** A real calendar day, `YYYY-MM-DD`. */
export function isDay(v: unknown): v is string {
  if (typeof v !== "string" || !/^\d{4}-\d\d-\d\d$/.test(v)) return false;
  const d = new Date(`${v}T00:00:00Z`);
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === v;
}

function ruleOf(v: unknown): Rule | null {
  if (!isObj(v) || !isDay(v.from)) return null;
  const set = [v.days, v.at, v.n].filter((x) => x !== undefined);
  if (set.length !== 1) return null;
  const rule: Rule = { from: v.from };
  if (v.days !== undefined) {
    if (typeof v.days !== "string" || !/^[A-Za-z-]{7}$/.test(v.days) || !/[A-Za-z]/.test(v.days)) return null;
    rule.days = v.days;
  }
  if (v.at !== undefined) {
    if (!Number.isInteger(v.at) || (v.at as number) < 1 || (v.at as number) > 31) return null;
    rule.at = v.at as number;
  }
  if (v.n !== undefined) {
    if (!Number.isInteger(v.n) || (v.n as number) < 1 || (v.n as number) > 7) return null;
    rule.n = v.n as number;
  }
  if (v.until !== undefined) {
    if (!isDay(v.until)) return null;
    rule.until = v.until;
  }
  if (v.moved !== undefined) {
    if (!isObj(v.moved)) return null;
    const moved = Object.entries(v.moved);
    if (moved.length > MAX_LIST || !moved.every(([a, b]) => isDay(a) && isDay(b))) return null;
    rule.moved = Object.fromEntries(moved) as Record<string, string>;
  }
  if (v.skip !== undefined) {
    if (!Array.isArray(v.skip) || v.skip.length > MAX_LIST || !v.skip.every(isDay)) return null;
    rule.skip = [...v.skip];
  }
  return rule;
}

/** `undefined` when the value isn't a `when` at all. */
function whenOf(v: unknown): When | undefined {
  if (v === null) return null;
  if (!isObj(v)) return undefined;
  if ("rule" in v) {
    const rule = ruleOf(v.rule);
    return rule && Object.keys(v).length === 1 ? { rule } : undefined;
  }
  if (!isDay(v.from)) return undefined;
  if (v.to === undefined) return { from: v.from };
  return isDay(v.to) && v.to >= v.from ? { from: v.from, to: v.to } : undefined;
}

const KINDS: readonly Basis["kind"][] = ["said", "mail", "calendar", "file"];
const BORN: readonly NonNullable<Basis["born"]>[] = ["mail", "calendar", "file"];

function basisOf(v: unknown): Basis | null {
  if (!isObj(v) || !KINDS.includes(v.kind as Basis["kind"])) return null;
  if (typeof v.note !== "string" || v.note.length > MAX_TITLE || !isDay(v.on)) return null;
  const basis: Basis = { kind: v.kind as Basis["kind"], note: v.note, on: v.on };
  if (v.ref !== undefined) {
    if (!str(v.ref, MAX_TITLE)) return null;
    basis.ref = v.ref;
  }
  if (v.born !== undefined) {
    if (!BORN.includes(v.born as NonNullable<Basis["born"]>)) return null;
    basis.born = v.born as NonNullable<Basis["born"]>;
  }
  return basis;
}

/**
 * The item, rebuilt from only the fields an item has, or null when anything is the wrong shape. Unknown fields are
 * left behind, so nothing a stranger added rides along into the app.
 */
export function itemOf(v: unknown): Item | null {
  if (!isObj(v) || !str(v.id, MAX_ID) || !str(v.title, MAX_TITLE) || !v.title.trim()) return null;
  if (typeof v.yes !== "boolean") return null;
  const of = v.of ?? null;
  if (of !== null && !str(of, MAX_ID)) return null;
  const when = whenOf(v.when);
  if (when === undefined) return null;
  const item: Item = { id: v.id, of, title: v.title, when, yes: v.yes };
  if (v.hue !== undefined) {
    if (!(HUES as readonly unknown[]).includes(v.hue)) return null;
    item.hue = v.hue as Item["hue"];
  }
  if (v.hours !== undefined) {
    if (v.hours !== null && !(finite(v.hours) && v.hours >= 0 && v.hours <= 24)) return null;
    item.hours = v.hours;
  }
  if (v.flex !== undefined) {
    if (typeof v.flex !== "boolean") return null;
    item.flex = v.flex;
  }
  if (v.amount !== undefined) {
    const a = v.amount;
    if (money(a)) item.amount = a;
    else if (Array.isArray(a) && a.length === 2 && money(a[0]) && money(a[1])) item.amount = [a[0], a[1]];
    else return null;
  }
  if (v.have !== undefined) {
    if (typeof v.have !== "boolean") return null;
    item.have = v.have;
  }
  if (v.pay !== undefined) {
    if (!isDay(v.pay)) return null;
    item.pay = v.pay;
  }
  if (v.basis !== undefined) {
    const basis = basisOf(v.basis);
    if (!basis) return null;
    item.basis = basis;
  }
  return item;
}

/** Every well-shaped item in a list; the rest are dropped. */
export function itemsOf(list: unknown): { items: Item[]; dropped: number } {
  if (!Array.isArray(list)) return { items: [], dropped: 0 };
  const items = list.map(itemOf).filter((i): i is Item => i !== null);
  return { items, dropped: list.length - items.length };
}
