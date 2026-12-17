// The person's money, as far as the app needs it: which currency they count in, and which figure is missing
// when a yes with a price is tried. Everything here stays on the device.
import { type Day, type Item, num, spanOf } from "days";
import { findAmounts } from "masking";

const BY_REGION: Record<string, string> = {
  IN: "INR",
  US: "USD",
  GB: "GBP",
  AU: "AUD",
  CA: "CAD",
  NZ: "NZD",
  SG: "SGD",
  AE: "AED",
  JP: "JPY",
  ZA: "ZAR",
  CH: "CHF",
  SE: "SEK",
  NO: "NOK",
  DK: "DKK",
  PL: "PLN",
  BR: "BRL",
  MX: "MXN",
  LK: "LKR",
  NP: "NPR",
  BD: "BDT",
  PK: "PKR",
  MY: "MYR",
  ID: "IDR",
  PH: "PHP",
  KE: "KES",
  NG: "NGN",
};
const EURO = new Set("AT BE CY DE EE ES FI FR GR HR IE IT LT LU LV MT NL PT SI SK".split(" "));

/** Where the clock says the person is, for places whose browsers are often set to another country's English. */
const BY_ZONE: Record<string, string> = {
  "Asia/Kolkata": "INR",
  "Asia/Calcutta": "INR",
  "Asia/Colombo": "LKR",
  "Asia/Kathmandu": "NPR",
  "Asia/Dhaka": "BDT",
  "Asia/Karachi": "PKR",
  "Asia/Dubai": "AED",
  "Asia/Singapore": "SGD",
};

/** A first guess: the clock's place, then the browser's languages. With neither, rupees. */
export function guessCurrency(
  languages: readonly string[] = navigator.languages ?? [navigator.language],
  zone: string = Intl.DateTimeFormat().resolvedOptions().timeZone,
): string {
  const here = BY_ZONE[zone];
  if (here) return here;
  for (const tag of languages) {
    let region: string | undefined;
    try {
      region = new Intl.Locale(tag).region;
    } catch {
      continue;
    }
    if (!region) continue;
    if (EURO.has(region)) return "EUR";
    const c = BY_REGION[region];
    if (c) return c;
  }
  return "INR";
}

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

/** A balance this recent stands for today, as the money rules say. */
const FRESH_DAYS = 7;

/**
 * The one figure to ask for, in this order: what is in the bank, when the next pay comes, what a usual week
 * costs. Null when nothing is missing that would change the answer.
 */
export function missingFigure(items: readonly Item[], today: Day): "bank" | "pay" | "usual" | null {
  const now = num(today);
  const bank = items.some((i) => {
    const on = spanOf(i);
    return i.have && typeof i.amount === "number" && on && now - num(on.from) <= FRESH_DAYS && num(on.from) <= now;
  });
  if (!bank) return "bank";
  const pay = items.some((i) => i.yes && !i.have && typeof i.amount === "number" && i.amount > 0);
  if (!pay) return "pay";
  if (!items.some((i) => i.yes && Array.isArray(i.amount))) return "usual";
  return null;
}
