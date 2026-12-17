// Every sentence the weeks say, in one place, so the rules of tone hold: few words, no scores, no scolding,
// and a blank day is "nothing I know of", never "free".
import { type Basis, type Day, type Item, type Money, type Piece, ruleOf, spanOf, type Verdict } from "days";

/** Monday first, like a rule's `days`. */
export const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"] as const;

const at = (d: Day) => new Date(`${d}T00:00Z`);
const fmt = (d: Day, o: Intl.DateTimeFormatOptions) => at(d).toLocaleDateString("en-GB", { ...o, timeZone: "UTC" });

/** "16 Jan". */
export const short = (d: Day): string => fmt(d, { day: "numeric", month: "short" });
/** "Sat 16 Jan". */
export const dayWords = (d: Day): string => fmt(d, { weekday: "short", day: "numeric", month: "short" });
/** "Saturday 16 January", for screen readers. */
export const dayLong = (d: Day): string => fmt(d, { weekday: "long", day: "numeric", month: "long" });

/** "15 to 17 Jan", "30 Jan to 1 Feb", "16 Jan". */
export function spanWords(from: Day, to: Day = from): string {
  if (from === to) return short(from);
  if (from.slice(0, 7) === to.slice(0, 7)) return `${Number(from.slice(8))} to ${short(to)}`;
  return `${short(from)} to ${short(to)}`;
}

const plural = (name: string) => `${name}s`;

/** "Saturdays", "Tuesdays and Thursdays", "the 1st of each month". */
export function ruleWords(item: Item): string {
  const rule = ruleOf(item);
  if (!rule) return "";
  let out = "";
  if (rule.days) {
    const on = WEEKDAYS.filter((_, i) => (rule.days?.[i] ?? "-") !== "-").map(plural);
    out = on.length === 7 ? "Every day" : on.length ? listWords(on) : "No day";
  } else if (rule.at != null) {
    out = rule.at >= 31 ? "The last day of each month" : `The ${ordinal(rule.at)} of each month`;
  } else if (rule.n != null) {
    out = rule.n === 1 ? "Once a week" : `${rule.n} times a week`;
  }
  return rule.until ? `${out} until ${short(rule.until)}` : out;
}

const ordinal = (n: number) => {
  const s = n % 100 >= 11 && n % 100 <= 13 ? "th" : (["th", "st", "nd", "rd"][n % 10] ?? "th");
  return `${n}${s}`;
};

/** When an item happens, in a few words. A missing day is said as missing, never filled in. */
export function whenWords(item: Item): string {
  const span = spanOf(item);
  if (span) return span.to && span.to !== span.from ? spanWords(span.from, span.to) : dayWords(span.from);
  if (ruleOf(item)) return ruleWords(item);
  return "No day yet";
}

/** "A, B and C". */
export function listWords(names: string[]): string {
  const u = [...new Set(names)];
  if (u.length < 2) return u[0] ?? "";
  return `${u.slice(0, -1).join(", ")} and ${u[u.length - 1]}`;
}

/**
 * "Long run" to "long run" mid-sentence. Names stay as written: one word is often a place ("Goa"), a
 * capital inside a word is a brand ("IndiGo"), and a possessive is a person ("Dad’s 60th").
 */
export function midSentence(title: string): string {
  const first = title.split(" ")[0] ?? "";
  if (first === title || /[’']s$/.test(first) || /[A-Z]/.test(first.slice(1))) return title;
  return (title[0] ?? "").toLowerCase() + title.slice(1);
}

/** The Yes button names what it accepts, so saying yes is never a surprise. */
export function yesWords(v: Verdict): string {
  if (v.weeks.clash.length) return "Yes anyway";
  const moved = v.moved.map((p) => midSentence(p.item.title));
  if (moved.length) return `Yes, and move the ${listWords(moved)}`;
  const lost = v.lost.map((p) => midSentence(p.item.title));
  if (lost.length) return `Yes, without ${listWords(lost)}`;
  const span = spanOf(v.trying);
  if (span) return `Yes, ${spanWords(span.from, span.to ?? span.from)}`;
  return v.trying.when == null && typeof v.trying.amount === "number" ? "Yes, buy it" : "Yes";
}

/** The person's own currency. India first; the app sets it from the locale and from what they type. */
let money = { currency: "INR", locale: "en-IN" };
let format: Intl.NumberFormat | null = null;

/** Show every amount in this currency from now on. An unknown code leaves things as they were. */
export function setCurrency(currency: string, locale?: string): void {
  const next = { currency, locale: currency === "INR" ? "en-IN" : (locale ?? money.locale) };
  try {
    format = new Intl.NumberFormat(next.locale, { style: "currency", currency, maximumFractionDigits: 0 });
    money = next;
  } catch {
    // An unknown currency or locale: keep the last good one.
  }
}
export const currencyOf = (): string => money.currency;

/** Money as the person writes it. This only formats; amounts never leave the device unlocked. */
export const cash = (n: number): string => {
  format ??= new Intl.NumberFormat(money.locale, {
    style: "currency",
    currency: money.currency,
    maximumFractionDigits: 0,
  });
  return format.format(n);
};

/** "Usually" is a range, not a figure to the rupee. */
const round = (n: number) => Math.round(n / 100) * 100;

/** The one money line under a try. Null when money has no part in this choice. */
export function moneyLine(m: Money | null): string | null {
  if (!m) return null;
  switch (m.kind) {
    case "unseen":
      return `I can’t see ${m.month}’s money yet.`;
    case "short":
      return `${cash(m.short)} short on ${short(m.on)}`;
    case "tight":
      return `${m.month} gets tight`;
    case "wont-hold":
      return `${m.month} won’t stretch`;
    case "fine":
      return `${m.month} still works`;
    case "no-usual":
      return `${cash(m.left)} left in ${m.month}`;
  }
}

/** The sentence under the money bar. */
export function moneyDetail(m: Money): string | null {
  switch (m.kind) {
    case "unseen":
      return null;
    case "short":
      return m.what
        ? `${m.what} goes out on ${short(m.on)} and the money isn’t there yet.`
        : `With your usual spending, the money runs out around ${short(m.on)}, before the next pay.`;
    case "tight":
    case "wont-hold":
      return `${cash(m.left)} left until ${short(m.until)}. You usually need ${cash(round(m.usual[0]))} to ${cash(round(m.usual[1]))}.`;
    case "fine":
      return `${cash(m.left)} left. That’s more than you usually need.`;
    case "no-usual":
      return `${cash(m.left)} left. I don’t know what you usually need yet.`;
  }
}

/** Under the sum in "how it adds up": what the figure means, without repeating it. */
export function afterSum(m: Money): string | null {
  switch (m.kind) {
    case "unseen":
      return null;
    case "short":
      return m.what
        ? `${m.what} goes out on ${short(m.on)} and the money isn’t there yet.`
        : `With your usual spending, the money runs out around ${short(m.on)}, before the next pay.`;
    case "tight":
    case "wont-hold":
      return `You usually need ${cash(round(m.usual[0]))} to ${cash(round(m.usual[1]))} in that time.`;
    case "fine":
      return "That’s more than you usually need in that time.";
    case "no-usual":
      return "I don’t know what you usually need yet.";
  }
}

const cap = (s: string) => (s[0] ?? "").toUpperCase() + s.slice(1);
/** A note that already says its day: "HDFC Bank, 15 Dec", "SBI, 28 Nov: 2 months running". */
const DAY_IN_NOTE = /\b\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b/;

/**
 * What a claim rests on, so a screen can always answer "how do you know?": where it came from and on which day.
 * "HDFC Bank, 15 Dec", "IndiGo booking Q4ZT8M, 12 Dec", "Your answer, 17 Dec". Changed by hand: it says so.
 */
export function basisWords(b: Basis | undefined): string {
  if (!b) return "You put this here.";
  const note = b.note.trim();
  if (b.kind === "said" && !b.born) {
    const what = !note || /^your sentence$/i.test(note) ? "Your words" : cap(note);
    return `${what}, ${short(b.on)}`;
  }
  const source = b.born ?? b.kind;
  const what = note || { said: "Your words", mail: "A mail", calendar: "Your calendar", file: "A file" }[source];
  const said = DAY_IN_NOTE.test(what) ? cap(what) : `${cap(what)}, ${short(b.on)}`;
  return b.born ? `${said}. You changed it.` : said;
}

/** Money as a change to a figure: "+₹61,000", "−₹1,800". */
export const signed = (n: number): string => (n < 0 ? `−${cash(-n)}` : `+${cash(n)}`);

/**
 * Places and names a person types in lower case, said the way they are written. Only words that are certain:
 * a place anywhere ("bros wedding jaipur"), a name only after "with", "to" or "and" ("lunch with ravi").
 */
const PLACES = new Map(
  (
    "Goa Coorg Kerala Jaipur Mumbai Delhi Bangalore Bengaluru Chennai Kochi Cochin Munnar Ooty Manali Shimla Pune " +
    "Hyderabad Kolkata Udaipur Jodhpur Jaisalmer Rishikesh Haridwar Pondicherry Puducherry Mysore Mysuru Hampi " +
    "Gokarna Ladakh Leh Kashmir Srinagar Sikkim Gangtok Darjeeling Agra Varanasi Amritsar Lonavala Alibaug " +
    "Wayanad Alleppey Alappuzha Varkala Kovalam Madurai Coimbatore Mangalore Mangaluru Chandigarh Lucknow " +
    "Ahmedabad Surat Vadodara Nagpur Nashik Indore Bhopal Guwahati Shillong Meghalaya Assam Rajasthan Gujarat " +
    "Punjab Himachal Uttarakhand Karnataka Tamil Nadu Andaman Lakshadweep Mussoorie Nainital Dharamshala " +
    "Kasol Spiti Kodaikanal Chikmagalur Pushkar Khajuraho Kutch Tirupati Vizag Visakhapatnam Thiruvananthapuram " +
    "Trivandrum Noida Gurgaon Gurugram Bali Dubai Singapore Thailand Bangkok Phuket Vietnam Japan Tokyo Paris " +
    "London Europe Italy Rome Spain Barcelona Lisbon Amsterdam Berlin Prague Vienna Switzerland Iceland Greece " +
    "Turkey Istanbul Egypt Kenya Australia Sydney Melbourne Canada Toronto America Nepal Kathmandu Bhutan " +
    "Lanka Maldives Malaysia Kuala Lumpur Hong Kong Seoul Korea China Mauritius Seychelles Scotland Ireland"
  )
    .split(" ")
    .map((w) => [w.toLowerCase(), w]),
);
const NAMES = new Set(
  (
    "ravi meera arjun priya rahul anjali amit neha rohan kavya aditya ananya vikram pooja sneha karan nisha " +
    "deepak divya suresh ramesh lakshmi kiran vijay ajay sanjay manish rajesh sunita geeta anita kavita arun " +
    "varun asha isha riya aarav vivaan ishaan diya aditi shreya sahil nikhil akash ankit swati shweta preeti " +
    "rekha usha meena vinod mohan gopal krishnan lata radhika ritu nandini tanvi tara zoya farah imran ayesha " +
    "fatima sameer salman irfan arjun jaya devika harish girish naveen praveen pradeep sandeep anil sunil " +
    "sarah emma olivia james david michael daniel sophia priyanka abhishek siddharth gaurav kunal manoj " +
    "venkat srinivas raghav madhav keshav pallavi shruti smita sudha uma vidya yamini"
  ).split(" "),
);
const BEFORE_NAME = new Set(["with", "to", "and", "&"]);

/** A title as typed, with certain places and names capitalised. Every other word is left as the person wrote it. */
export function tidyTitle(title: string): string {
  const words = title.split(/(\s+)/);
  let prev = "";
  return words
    .map((w) => {
      if (/^\s+$/.test(w)) return w;
      const m = /^([a-z]+)([’']s)?([^a-z]*)$/.exec(w);
      const before = prev;
      prev = w.toLowerCase();
      if (!m) return w;
      const [, word = "", poss = "", rest = ""] = m;
      const place = PLACES.get(word);
      if (place) return place + poss + rest;
      if (NAMES.has(word) && BEFORE_NAME.has(before)) return cap(word) + poss + rest;
      return w;
    })
    .join("");
}

/**
 * The line for a try that lands on whole days already spoken for, in plain words: what a yes would make the person
 * miss. "You’d miss Bros wedding Jaipur and one Marathon training."
 */
export function clashWords(clash: Piece[]): string {
  const byTitle = new Map<string, { days: Set<Day>; repeats: boolean }>();
  for (const p of clash) {
    const t = byTitle.get(p.item.title) ?? { days: new Set<Day>(), repeats: false };
    t.days.add(p.from);
    // Only a rhythm repeats; a one-off that belongs to a want (a kiln install for the shop) is named as itself.
    t.repeats ||= ruleOf(p.item) != null;
    byTitle.set(p.item.title, t);
  }
  const named = [...byTitle].map(([title, t]) =>
    !t.repeats
      ? title
      : t.days.size === 1
        ? `one ${title}`
        : t.days.size === 2
          ? `${title} twice`
          : `${title} ${t.days.size} times`,
  );
  const all = `You’d miss ${listWords(named)}.`;
  if (all.length <= 72 || named.length < 2) return all;
  return `You’d miss ${named[0]} and ${named.length - 1} more.`;
}

/** The one line at the top of a try: the rules' own line, or what a clash would make the person miss. */
export const headlineOf = (v: Verdict): string => (v.weeks.clash.length ? clashWords(v.weeks.clash) : v.headline);

/** Screen-reader name for a whole weekend. */
export const weekendWords = (saturday: Day): string => `the weekend of ${short(saturday)}`;
