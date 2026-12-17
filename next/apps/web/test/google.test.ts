// Google, with an injected fetch and invented mail. Checks the key never lands in storage or the address,
// that only Google's read APIs are called, and that what comes back reads into the right facts.
import { readLetter, toItems } from "mail";
import { describe, expect, it } from "vitest";
import type { Env } from "../src/google/auth.ts";
import {
  authUrl,
  connect,
  disconnect,
  fetchEvents,
  fetchLetters,
  finish,
  isGoogleError,
  query,
  token,
} from "../src/google/index.ts";
import { connects } from "../worker/headers.ts";

function fakeEnv(hash = "") {
  const store = new Map<string, string>();
  const calls: { assigned?: string; replaced?: string } = {};
  const env: Env = {
    location: {
      hash,
      pathname: "/weeks",
      search: "",
      origin: "https://next.example",
      assign: (u) => {
        calls.assigned = String(u);
      },
    },
    history: {
      replaceState: (_s, _t, u) => {
        calls.replaced = String(u);
      },
    },
    storage: {
      getItem: (k) => store.get(k) ?? null,
      setItem: (k, v) => void store.set(k, v),
      removeItem: (k) => void store.delete(k),
    },
    now: () => 1_000_000,
    random: (n) => new Uint8Array(n).fill(7),
  };
  return { env, store, calls };
}

describe("connecting", () => {
  it("asks Google for read-only mail and calendar, by redirect, with a one-time state", () => {
    const u = new URL(
      authUrl({ clientId: "cid", redirectUri: "https://next.example/weeks", state: "s1", wants: ["mail", "calendar"] }),
    );
    expect(u.origin + u.pathname).toBe("https://accounts.google.com/o/oauth2/v2/auth");
    expect(u.searchParams.get("response_type")).toBe("token");
    expect(u.searchParams.get("scope")).toBe(
      "https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/calendar.events.readonly",
    );
    expect(u.searchParams.get("state")).toBe("s1");
  });

  it("goes and comes back: the key leaves the address at once and lives only in memory", () => {
    const a = fakeEnv();
    connect({ clientId: "cid" }, a.env);
    const state = new URL(a.calls.assigned as string).searchParams.get("state") as string;
    expect(a.store.get("jarvis.google.state")).toBe(state);

    const b = fakeEnv(
      `#state=${state}&access_token=ya29.invented&token_type=Bearer&expires_in=3599&scope=${encodeURIComponent("https://www.googleapis.com/auth/gmail.readonly")}`,
    );
    b.store.set("jarvis.google.state", state);
    expect(finish(b.env)).toEqual({ ok: true, wants: ["mail"] });
    expect(b.calls.replaced).toBe("/weeks");
    expect(b.store.size).toBe(0);
    expect(token(1_000_000)).toBe("ya29.invented");
    expect(token(1_000_000 + 3600 * 1000)).toBeNull();
  });

  it("ignores a return it did not start, and a refusal", () => {
    const b = fakeEnv("#state=other&access_token=ya29.stolen&expires_in=3599");
    b.store.set("jarvis.google.state", "mine");
    expect(finish(b.env)).toMatchObject({ ok: false, why: "mismatch" });
    expect(token(1_000_000)).toBeNull();
    expect(b.calls.replaced).toBe("/weeks");

    const c = fakeEnv("#state=mine&error=access_denied");
    c.store.set("jarvis.google.state", "mine");
    expect(finish(c.env)).toMatchObject({ ok: false, why: "refused" });
    expect(finish(fakeEnv("").env)).toBeNull();
  });

  it("forgets the key and says where to remove access", () => {
    const d = disconnect();
    expect(d.where).toBe("https://myaccount.google.com/connections");
    expect(token()).toBeNull();
  });
});

const b64 = (s: string) => Buffer.from(s, "utf8").toString("base64url");
const msg = (id: string, from: string, subject: string, ms: number, parts: object) => ({
  id,
  internalDate: String(ms),
  payload: {
    mimeType: "multipart/alternative",
    headers: [
      { name: "Authentication-Results", value: `mx.google.com; dkim=pass header.i=@${from.split("@")[1]} header.s=k1` },
      { name: "From", value: `Alerts <${from}>` },
      { name: "Subject", value: subject },
    ],
    parts,
  },
});
const DAY = Date.parse("2026-12-15T04:30:00Z");

function fakeGoogle() {
  const hosts = new Set<string>();
  let inFlight = 0;
  let most = 0;
  let throttled = false;
  const messages: Record<string, object> = {
    a: msg("a", "alerts@hdfcbank.net", "UPI txn", DAY, [
      {
        mimeType: "text/plain",
        headers: [{ name: "Content-Type", value: "text/plain; charset=UTF-8" }],
        body: {
          data: b64(
            "Rs.450.00 has been debited from account 4821 to VPA ravi.s@okicici RAVI S on 15-12-26. Avl bal Rs 40,000.00 ✓",
          ),
        },
      },
    ]),
    b: msg("b", "reservations@customer.goindigo.in", "Your itinerary", DAY, [
      {
        mimeType: "text/plain",
        body: {
          data: b64(
            "Booking confirmed\nPNR: K7QX2M\n6E 2134 | BLR → GOI | Fri, 15 Jan 2027 | 06:10\n6E 2137 | GOI → BLR | Sun, 17 Jan 2027 | 21:30",
          ),
        },
      },
      { mimeType: "application/pdf", filename: "ticket.pdf", body: { attachmentId: "x" } },
    ]),
    c: msg("c", "info@account.netflix.com", "Renewal", DAY, [
      {
        mimeType: "text/html",
        body: { data: b64("<p>Your membership will renew on 20 January 2027.</p><p>You’ll be charged ₹649.</p>") },
      },
    ]),
  };
  const f = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input));
    hosts.add(url.href);
    expect(new Headers(init?.headers).get("authorization")).toBe("Bearer ya29.invented");
    inFlight++;
    most = Math.max(most, inFlight);
    await new Promise((r) => setTimeout(r, 1));
    inFlight--;
    const json = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
      new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", ...headers } });
    if (url.pathname.endsWith("/messages")) {
      return url.searchParams.get("pageToken")
        ? json({ messages: [{ id: "c" }] })
        : json({ messages: [{ id: "a" }, { id: "b" }], nextPageToken: "p2" });
    }
    const id = url.pathname.split("/").pop() as string;
    if (id === "b" && !throttled) {
      throttled = true;
      return json({ error: { code: 429 } }, 429, { "retry-after": "2" });
    }
    if (url.pathname.includes("/calendars/primary/events")) return json(calendar);
    return json(messages[id]);
  }) as typeof fetch;
  return { f, hosts, most: () => most };
}

const calendar = {
  items: [
    ...["2026-12-22", "2026-12-29", "2027-01-05", "2027-01-19"].map((d) => ({
      id: `yoga_${d}`,
      recurringEventId: "yoga",
      summary: "Yoga",
      start: { dateTime: `${d}T07:00:00+05:30` },
      end: { dateTime: `${d}T08:00:00+05:30` },
      originalStartTime: { dateTime: `${d}T07:00:00+05:30` },
    })),
    {
      id: "yoga_moved",
      recurringEventId: "yoga",
      summary: "Yoga",
      start: { dateTime: "2027-01-13T07:00:00+05:30" },
      end: { dateTime: "2027-01-13T08:00:00+05:30" },
      originalStartTime: { dateTime: "2027-01-12T07:00:00+05:30" },
    },
    { id: "w", summary: "Cousin’s wedding", start: { date: "2027-01-23" }, end: { date: "2027-01-25" } },
    {
      id: "no",
      summary: "Team lunch",
      start: { dateTime: "2027-01-08T13:00:00+05:30" },
      end: { dateTime: "2027-01-08T14:00:00+05:30" },
      attendees: [{ self: true, responseStatus: "declined" }],
    },
    {
      id: "loc",
      eventType: "workingLocation",
      summary: "Home",
      start: { date: "2027-01-04" },
      end: { date: "2027-01-05" },
    },
    {
      id: "r",
      summary: "Call Ravi back",
      transparency: "transparent",
      start: { dateTime: "2027-01-06T18:00:00+05:30" },
      end: { dateTime: "2027-01-06T18:15:00+05:30" },
    },
  ],
};

describe("reading mail", () => {
  it("keeps the search narrow and short enough for Gmail", () => {
    const q = query("2026-09-08");
    expect(q.startsWith("after:2026/09/08 ")).toBe(true);
    expect(q.length).toBeLessThan(1500);
  });

  it("reads matching mail through Gmail only, a few at a time, waiting when told to slow down", async () => {
    const g = fakeGoogle();
    const waits: number[] = [];
    const progress: number[] = [];
    const letters = await fetchLetters("ya29.invented", {
      fetch: g.f,
      today: "2026-12-17",
      timeZone: "Asia/Kolkata",
      at: 2,
      wait: async (ms) => void waits.push(ms),
      onProgress: (p) => progress.push(p.read),
    });
    expect(letters.map((l) => l.id)).toEqual(["a", "b", "c"]);
    expect(waits).toEqual([2000]);
    expect(g.most()).toBeLessThanOrEqual(2);
    expect(progress.at(-1)).toBe(3);
    for (const h of g.hosts) expect(connects(h), h).toBe(true);
    expect(letters[0]).toMatchObject({ on: "2026-12-15", signedBy: "hdfcbank.net" });
    expect(letters[0]?.text).toContain("✓");
    expect(letters[2]?.html).toContain("₹649");

    const facts = letters.flatMap(readLetter);
    expect(facts.map((f) => f.kind).sort()).toEqual(["balance", "booking", "due", "spent"]);
    const found = toItems(facts, { today: "2026-12-17", items: [], looked: letters.length });
    expect(found.items.map((i) => i.title).sort()).toEqual(["Goa and back", "HDFC Bank account ••4821", "Netflix"]);
    expect(found.used).toBe(3);
  });

  it("stops and forgets the key when Google says it has expired", async () => {
    const f = (async () => new Response("{}", { status: 401 })) as unknown as typeof fetch;
    const err = await fetchLetters("ya29.old", { fetch: f, today: "2026-12-17" }).catch((e) => e);
    expect(isGoogleError(err) && err.why).toBe("expired");
  });
});

describe("reading the calendar", () => {
  it("reads twelve weeks as rhythms and days, leaving out declined and location-only entries", async () => {
    const g = fakeGoogle();
    const facts = await fetchEvents("ya29.invented", { fetch: g.f, from: "2026-12-17", timeZone: "Asia/Kolkata" });
    for (const h of g.hosts) expect(connects(h), h).toBe(true);
    const titles = facts.map((f) => (f.kind === "event" ? `${f.title} ${f.from}` : ""));
    expect(titles).toEqual([
      "Cousin’s wedding 2027-01-23",
      "Call Ravi back 2027-01-06",
      "Yoga 2026-12-22",
      "Yoga 2027-01-13",
    ]);
    expect(facts[0]).toMatchObject({ to: "2027-01-24", hours: null });
    expect(facts[1]).toMatchObject({ hours: 0 });
    expect(facts[2]).toMatchObject({
      hours: 1,
      repeats: { days: "-T-----", until: "2027-01-19", skip: ["2027-01-12"] },
    });
  });
});

describe("what the page may talk to", () => {
  it("reaches only the read addresses, not Drive, uploads or anyone else", () => {
    expect(connects("https://gmail.googleapis.com/gmail/v1/users/me/messages?q=x")).toBe(true);
    expect(connects("https://gmail.googleapis.com/gmail/v1/users/me/messages/abc?format=full")).toBe(true);
    expect(connects("https://www.googleapis.com/calendar/v3/calendars/primary/events?x=1")).toBe(true);
    for (const no of [
      "https://www.googleapis.com/upload/drive/v3/files?uploadType=media",
      "https://www.googleapis.com/drive/v3/files",
      "https://gmail.googleapis.com/upload/gmail/v1/users/me/messages",
      "https://gmail.googleapis.com/gmail/v1/users/me/drafts",
      "https://www.googleapis.com/calendar/v3/calendars/other/events",
      "https://evil.test/",
    ])
      expect(connects(no), no).toBe(false);
  });
});
