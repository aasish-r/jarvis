// Schema.org markup in mail (JSON-LD and microdata): what airlines, hotels and ticket sites put there for
// machines. Read before the text, because it says plainly what the text says in a layout.
import type { Day } from "days";
import { jsonLd, microdata } from "./html.ts";
import { plain } from "./money.ts";
import { cityOf } from "./places.ts";
import { nameCase } from "./text.ts";
import type { Fact } from "./types.ts";
import { date } from "./when.ts";

type Thing = Record<string, unknown>;
type Booking = Extract<Fact, { kind: "booking" }>;
type Due = Extract<Fact, { kind: "due" }>;
export type Marked = Omit<Booking, "ref" | "on" | "source"> | Omit<Due, "ref" | "on" | "source">;

const isThing = (v: unknown): v is Thing => typeof v === "object" && v !== null && !Array.isArray(v);
const first = (v: unknown): unknown => (Array.isArray(v) ? v[0] : v);
const typeOf = (t: Thing): string => {
  const raw = first(t["@type"]);
  return typeof raw === "string" ? raw.replace(/^https?:\/\/schema\.org\//i, "") : "";
};
const str = (v: unknown): string => {
  const x = first(v);
  if (typeof x === "string") return x.trim();
  if (typeof x === "number") return String(x);
  if (isThing(x)) return str(x.name ?? x["@id"] ?? "");
  return "";
};
const obj = (v: unknown): Thing => {
  const x = first(v);
  return isThing(x) ? x : {};
};

/** Flatten JSON-LD shapes (arrays, `@graph`) into a list of things. */
function flatten(v: unknown, out: Thing[] = []): Thing[] {
  if (Array.isArray(v)) for (const x of v) flatten(x, out);
  else if (isThing(v)) {
    if (Array.isArray(v["@graph"])) flatten(v["@graph"], out);
    if (v["@type"]) out.push(v);
  }
  return out;
}

/** The local day a schema.org date or date-time names. The written date is the local one, whatever the offset. */
function dayOf(v: unknown, near: Day): Day | null {
  const s = str(v);
  if (!s) return null;
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s);
  if (m) return `${m[1]}-${m[2]}-${m[3]}`;
  return date(s, near, "future");
}

/** The end day, never before the start: a markup slip must not make a booking end before it begins. */
const notBefore = (from: Day, to: Day): Day => (to.localeCompare(from) < 0 ? from : to);
const hasTime = (s: string) => /T\d{2}:\d{2}/.test(s);
/** Hours between two written date-times on the same day, from their wall clocks. */
function hoursBetween(a: string, b: string): number | undefined {
  const x = /^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})/.exec(a);
  const y = /^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})/.exec(b);
  if (!x || !y || x[1] !== y[1]) return undefined;
  const h = (Number(y[2]) * 60 + Number(y[3]) - Number(x[2]) * 60 - Number(x[3])) / 60;
  return h > 0 ? Math.max(0.25, Math.round(h * 4) / 4) : undefined;
}

const cancelled = (t: Thing) => /cancel/i.test(str(t.reservationStatus));

function price(t: Thing): number | undefined {
  const raw = t.totalPrice ?? t.price ?? obj(t.priceSpecification).price ?? obj(t.totalPaymentDue).price;
  const cur = str(t.priceCurrency ?? obj(t.priceSpecification).priceCurrency ?? obj(t.totalPaymentDue).priceCurrency);
  if (cur && !/^(?:INR|Rs\.?|₹)$/i.test(cur)) return undefined;
  const p = typeof raw === "number" ? raw : plain(str(raw));
  return p !== null && p !== undefined && p > 0 ? p : undefined;
}

function place(v: unknown): string {
  const t = obj(v);
  const byCode = cityOf(str(t.iataCode));
  if (byCode) return byCode;
  const addr = obj(t.address);
  const city = str(addr.addressLocality) || str(t.addressLocality);
  const name = str(t.name);
  return nameCase(city || name || str(t.iataCode));
}

/** One reservation thing to a booking, or null when it does not say enough. */
function reservation(t: Thing, near: Day): Marked | null {
  const type = typeOf(t);
  const what = obj(t.reservationFor);
  const code = str(t.reservationNumber ?? t.reservationId ?? t.confirmationNumber) || undefined;
  const amount = price(t);
  const base = {
    kind: "booking" as const,
    ...(code ? { code } : {}),
    ...(amount ? { amount } : {}),
    ...(cancelled(t) ? { cancelled: true } : {}),
  };
  if (type === "FlightReservation" || type === "TrainReservation" || type === "BusReservation") {
    const from = dayOf(what.departureTime ?? t.departureTime, near);
    if (!from) return null;
    const to = dayOf(what.arrivalTime, near) ?? from;
    const sort = type === "FlightReservation" ? "flight" : type === "TrainReservation" ? "train" : "bus";
    const dest = place(
      what.arrivalAirport ?? what.arrivalStation ?? what.arrivalBusStop ?? what.toLocation ?? what.arrivalLocation,
    );
    const origin = place(what.departureAirport ?? what.departureStation ?? what.departureBusStop);
    const noun = sort === "flight" ? "Flight" : sort === "train" ? "Train" : "Bus";
    return {
      ...base,
      sort,
      title: dest ? `${noun} to ${dest}` : noun,
      from,
      to: notBefore(from, to),
      ...(origin ? { origin } : {}),
      ...(dest ? { dest } : {}),
    } as Marked;
  }
  if (type === "LodgingReservation") {
    const from = dayOf(t.checkinTime ?? t.checkinDate, near);
    const to = dayOf(t.checkoutTime ?? t.checkoutDate, near);
    if (!from || !to) return null;
    const name = str(what.name);
    return {
      ...base,
      sort: "stay",
      title: name ? `Stay at ${nameCase(name)}` : "Stay",
      from,
      to: notBefore(from, to),
    };
  }
  if (type === "EventReservation") {
    const from = dayOf(what.startDate ?? t.startDate, near);
    if (!from) return null;
    const to = dayOf(what.endDate, near) ?? from;
    const name = str(what.name);
    if (!name) return null;
    // A show with a time takes its hours, not the whole day; three when the end isn't given.
    const h =
      hoursBetween(str(what.startDate ?? t.startDate), str(what.endDate)) ??
      (hasTime(str(what.startDate ?? t.startDate)) ? 3 : undefined);
    return {
      ...base,
      sort: "event",
      title: nameCase(name),
      from,
      to: notBefore(from, to),
      ...(h && to <= from ? { hours: h } : {}),
    };
  }
  if (type === "RentalCarReservation") {
    const from = dayOf(t.pickupTime, near);
    const to = dayOf(t.dropoffTime, near);
    if (!from || !to) return null;
    return { ...base, sort: "car", title: "Car hire", from, to: notBefore(from, to) };
  }
  if (type === "FoodEstablishmentReservation") {
    const from = dayOf(t.startTime, near);
    const name = str(what.name);
    if (!from || !name) return null;
    return { ...base, sort: "table", title: `Table at ${nameCase(name)}`, from, to: from, hours: 2 };
  }
  return null;
}

function invoice(t: Thing, near: Day, who: string): Marked | null {
  if (/complete|paid/i.test(str(t.paymentStatus))) return null;
  const due = dayOf(t.paymentDueDate ?? t.paymentDue, near);
  const amount = price(t);
  if (!due || !amount) return null;
  const by = str(t.provider ?? t.broker) || who;
  return { kind: "due", what: `${by} bill`, amount, due };
}

/** Bookings and bills the page's markup states. Several passengers on one flight are one booking. */
export function readMarkup(html: string, near: Day, who: string): (Marked & { origin?: string; dest?: string })[] {
  const things = [...jsonLd(html).flatMap((v) => flatten(v)), ...microdata(html).flatMap((v) => flatten(v))];
  const out: (Marked & { origin?: string; dest?: string })[] = [];
  const seen = new Set<string>();
  for (const t of things) {
    const type = typeOf(t);
    const m = type === "Invoice" ? invoice(t, near, who) : /Reservation$/.test(type) ? reservation(t, near) : null;
    if (!m) continue;
    const key = JSON.stringify(m);
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(m);
  }
  return out;
}
