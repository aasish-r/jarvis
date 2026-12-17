// Rupee figures as written in mail: "Rs.1,23,456.50", "INR 500", "₹ 2,000", "Rs 500/-", "Rs. INR 1,06,621.62".
// A bare number is never money ("card ending 5000", a reference). Foreign figures never count as rupees.

export interface Figure {
  value: number;
  start: number;
  end: number;
  foreign: boolean;
  /** No currency word beside it, only written like money ("1,99,473.16"). */
  bare: boolean;
  /** "Dr", "CR" or "OD" (overdrawn) written right after it. */
  side?: "dr" | "cr" | "od";
  /** Written as below zero: a minus or "(-)" before it, or the whole figure in brackets ("(1,200.00)"). */
  minus?: boolean;
}

const CUR = String.raw`(?:rs\.?|inr|₹|rupees)`;
const FOREIGN = String.raw`(?:usd|us\$|\$|eur|€|gbp|£|aed|sgd|thb|myr|aud|cad|jpy)`;
// Strict grouping: Indian 1,23,456 or Western 123,456, else a plain digit run; then up to two decimals.
const GROUPED = String.raw`(?:\d{1,2}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+)`;
const NUMBER = String.raw`(?:${GROUPED}|\d+)(?:\.\d{1,2})?`;
const TOKEN = new RegExp(
  String.raw`(?:(?<pre>(?<![a-z])${CUR}\s*[:.]?\s*(?:${CUR}\s*[:.]?\s*)?(?<sign>\(-\)\s*|[-−](?=\d))?)|(?<fpre>(?<![a-z])${FOREIGN}\s*))?(?<!\d)(?<!\d,)(?<!\d\.)(?<num>${NUMBER})(?![\d]|,\d|\.\d|[^\W\d_])(?:(?<post>\s*(?:/-|inr\b|rupees\b|rs\b))|(?<fpost>\s*(?:usd|eur|gbp|aed|sgd)\b))?(?:\s*(?<side>dr|cr|od)\b\.?)?`,
  "gi",
);
const NOT_MONEY_AFTER = /^\s*(?:%|x\b|points?\b|pts\b|km\b|kg\b|mins?\b|hrs?\b|am\b|pm\b|days?\b|nights?\b|months?\b)/i;
const WHOLE = new RegExp(String.raw`^(?:${GROUPED}|\d+)$`);

function toNumber(num: string): number | null {
  const [whole = "", frac = ""] = num.split(".");
  if (!WHOLE.test(whole)) return null;
  const n = Number(whole.replace(/,/g, "") + (frac ? `.${frac}` : ""));
  return Number.isFinite(n) ? Math.round(n * 100) / 100 : null;
}

/** Every money figure in the text, in order. */
export function figures(text: string): Figure[] {
  const out: Figure[] = [];
  for (const m of text.matchAll(TOKEN)) {
    const g = m.groups ?? {};
    const num = g.num ?? "";
    const numAt = (m.index ?? 0) + m[0].indexOf(num, (g.pre ?? g.fpre ?? "").length);
    const after = text.slice(numAt + num.length, numAt + num.length + 12);
    const marked = Boolean(g.pre || g.post);
    const foreign = Boolean(g.fpre || g.fpost);
    // Unmarked, it must still be written like money: grouped, or with paise.
    if (!marked && !foreign && !/,\d{3}(?:\.|$)|\.\d{2}$/.test(num)) continue;
    // "5 mins", "2 nights", "10 points" are not money; "Rs. 5,230.00 Min Due" is, because it says rupees.
    if (/^\s*%/.test(after) || (!marked && NOT_MONEY_AFTER.test(after))) continue;
    // A date or a time right after a currency word is not an amount: "INR 12/12/26" never happens, "Rs 12:30" never does.
    if (/^[/:-]\d/.test(after)) continue;
    const value = toNumber(num);
    if (value === null) continue;
    const side = g.side ? (g.side.toLowerCase() as "dr" | "cr" | "od") : undefined;
    const start = m.index ?? 0;
    // Below zero: a minus or "(-)" before the figure or its currency word, or a bare figure alone in brackets
    // as accounts write it ("(1,200.00)"). "(INR 1,078.17)" beside a foreign figure is not below zero.
    const minus =
      Boolean(g.sign) ||
      /(?:\(-\)\s*|(?<![\w-])[-−])$/.test(text.slice(Math.max(0, start - 4), start)) ||
      (!g.pre &&
        /\(\s*$/.test(text.slice(Math.max(0, start - 2), start)) &&
        /^\s*\)/.test(text.slice(start + m[0].length)));
    out.push({
      value,
      start,
      end: start + m[0].length,
      foreign,
      bare: !marked && !foreign,
      ...(side ? { side } : {}),
      ...(minus ? { minus } : {}),
    });
  }
  return out;
}

export const rupees = (text: string): Figure[] => figures(text).filter((f) => !f.foreign && f.value > 0);

/** One amount string, or null when it is not exactly one amount ("1,234.50", "₹ 500", "Rs. 99/-"). */
export function amount(text: string): number | null {
  const t = text.trim();
  const m = new RegExp(String.raw`^(?:${CUR}\s*[:.]?\s*)?(${NUMBER})\s*(?:/-)?\s*(?:${CUR})?$`, "i").exec(t);
  if (!m?.[1]) return null;
  return toNumber(m[1]);
}

/** A plain figure as a statement or a schema.org price writes it: "1234.50", "-1,234.50", "1,234.50 Dr". */
export function plain(text: string): number | null {
  let t = text.trim().replace(/^(?:rs\.?|inr|₹)\s*/i, "");
  let sign = 1;
  if (/^\(.*\)$/.test(t)) {
    sign = -1;
    t = t.slice(1, -1);
  }
  if (/^-/.test(t)) {
    sign = -1;
    t = t.slice(1).trim();
  }
  const dr = /\s*dr\.?$/i.test(t);
  t = t.replace(/\s*(?:dr|cr)\.?$/i, "");
  if (!/^\d[\d,]*(?:\.\d+)?$/.test(t)) return null;
  const n = Number(t.replace(/,/g, ""));
  if (!Number.isFinite(n)) return null;
  return Math.round(n * 100 * sign * (dr ? -1 : 1)) / 100;
}
