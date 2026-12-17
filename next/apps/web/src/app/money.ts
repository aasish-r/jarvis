// The person's money, as far as the app needs it: which currency they count in, and which figure is missing
// when a yes with a price is tried. Everything here stays on the device.
import { type Day, type Item, num, spanOf } from "days";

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

export { readAmount } from "../weeks/amount.ts";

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
