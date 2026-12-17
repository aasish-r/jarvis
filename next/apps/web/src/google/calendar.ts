// The next twelve weeks of the person's main Google calendar, read into this tab as event facts.
// Repeating events come back as rhythms, with the weeks that were skipped or moved written in.
import type { Day } from "days";
import { iso, num } from "days";
import { type Fact, foldSeries, localDay, type Occurrence } from "mail";
import { get, type ReadOptions } from "./gmail.ts";

const API = "https://www.googleapis.com/calendar/v3/calendars/primary/events";

interface When {
  date?: string;
  dateTime?: string;
  timeZone?: string;
}
export interface CalendarEvent {
  id: string;
  status?: string;
  summary?: string;
  start?: When;
  end?: When;
  transparency?: string;
  eventType?: string;
  recurringEventId?: string;
  originalStartTime?: When;
  attendees?: { self?: boolean; responseStatus?: string }[];
}

/** Minutes past local midnight of an instant in a zone. */
function minutes(ms: number, zone: string): number {
  const p = new Intl.DateTimeFormat("en-GB", {
    timeZone: zone,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(ms);
  const g = (t: string) => Number(p.find((x) => x.type === t)?.value ?? 0);
  return g("hour") * 60 + g("minute");
}

const dayOf = (w: When | undefined, zone: string): Day | null =>
  w?.date ?? (w?.dateTime ? localDay(Date.parse(w.dateTime), zone) : null);

/** One Google event to one occurrence, or null when it holds no time of the person's. */
export function toOccurrence(e: CalendarEvent, zone: string): Occurrence | null {
  if (e.status === "cancelled" || e.eventType === "workingLocation") return null;
  if (e.attendees?.some((a) => a.self && a.responseStatus === "declined")) return null;
  const from = dayOf(e.start, zone);
  if (!from) return null;
  const title = e.summary?.trim() || "Busy";
  const was = dayOf(e.originalStartTime, zone) ?? undefined;
  const series = e.recurringEventId ? { series: e.recurringEventId } : {};
  const base = { ref: e.id, title, from, ...series, ...(was && was !== from ? { was } : {}) };
  if (e.start?.date) {
    // All-day: Google's end date is the day after.
    const end = e.end?.date ? iso(Math.max(num(from), num(e.end.date) - 1)) : from;
    return { ...base, to: end, hours: e.transparency === "transparent" ? 0 : null };
  }
  const s = Date.parse(e.start?.dateTime ?? "");
  const t = Date.parse(e.end?.dateTime ?? "") || s + 3_600_000;
  const endDay = localDay(t - 1, zone);
  if (endDay !== from) return { ...base, to: endDay, hours: null };
  const hours = e.transparency === "transparent" ? 0 : Math.max(0.25, Math.round(((t - s) / 3_600_000) * 4) / 4);
  // Midnight-to-midnight written as times is a whole day.
  return { ...base, to: from, hours: minutes(s, zone) === 0 && hours >= 24 ? null : hours };
}

export interface EventOptions extends Pick<ReadOptions, "fetch" | "wait" | "signal" | "timeZone"> {
  from?: Day;
  weeks?: number;
}

/** The person's own calendar from `from` (today) for `weeks` (12), as event facts. */
export async function fetchEvents(token: string, o: EventOptions = {}): Promise<Fact[]> {
  const zone = o.timeZone ?? Intl.DateTimeFormat().resolvedOptions().timeZone;
  const from = o.from ?? localDay(Date.now(), zone);
  const to = iso(num(from) + (o.weeks ?? 12) * 7);
  // A day's start in the person's zone, as an instant Google understands.
  const start = (d: Day) => new Date(Date.parse(`${d}T00:00:00Z`) - offsetMs(d, zone)).toISOString();
  const params = new URLSearchParams({
    timeMin: start(from),
    timeMax: start(to),
    singleEvents: "true",
    orderBy: "startTime",
    maxResults: "250",
    fields:
      "nextPageToken,items(id,status,summary,start,end,transparency,eventType,recurringEventId,originalStartTime,attendees(self,responseStatus))",
  });
  const occ: Occurrence[] = [];
  let page: string | undefined;
  do {
    if (page) params.set("pageToken", page);
    const r = await get<{ items?: CalendarEvent[]; nextPageToken?: string }>(`${API}?${params.toString()}`, token, o);
    for (const e of r.items ?? []) {
      const x = toOccurrence(e, zone);
      if (x) occ.push(x);
    }
    page = r.nextPageToken;
  } while (page);
  return foldSeries(occ, "Google Calendar", from, to);
}

/** The zone's offset from UTC at noon on a day, in ms. */
function offsetMs(d: Day, zone: string): number {
  const noon = Date.parse(`${d}T12:00:00Z`);
  const p = new Intl.DateTimeFormat("en-US", {
    timeZone: zone,
    hourCycle: "h23",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).formatToParts(noon);
  const g = (t: string) => Number(p.find((x) => x.type === t)?.value ?? 0);
  return Date.UTC(g("year"), g("month") - 1, g("day"), g("hour"), g("minute")) - noon;
}
