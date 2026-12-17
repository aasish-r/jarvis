import Anthropic from "@anthropic-ai/sdk";
import type { Item } from "days";
import { describe, expect, it } from "vitest";
import { hide, type ReadReply, read, SYSTEM, type WireItem, wantsOf } from "../src/index.ts";
import { answerRead, matchCode, type ReadServer, readCapped } from "../src/server.ts";

// Every value is invented. The card number is the standard test number.
const today = "2026-12-17";
const CODES = "meera-invite-0001, ravi-invite-0002";
const wire = (over: Partial<WireItem> = {}): WireItem => ({
  title: "Gym",
  of: null,
  span: null,
  weekly: { days: null, times: 3, from: null, until: null },
  monthly: null,
  vague: false,
  hours: 1,
  flexible: true,
  settled: true,
  amount: null,
  direction: null,
  have: false,
  everyday: false,
  ...over,
});

interface Fake {
  server: ReadServer;
  /** Bodies the SDK sent to Claude. */
  sent: string[];
  taken: string[];
}

/** A real SDK client whose fetch answers like the Messages API. `answer` sees the user turn. */
function fake(
  answer: (turn: { text: string; wants: { id: string; title: string }[] }) => unknown,
  opts: { stop?: string; take?: boolean; status?: number } = {},
): Fake {
  const sent: string[] = [];
  const taken: string[] = [];
  const fetch = async (_url: unknown, init?: RequestInit) => {
    const body = String(init?.body ?? "");
    sent.push(body);
    if (opts.status) return new Response(JSON.stringify({ type: "error" }), { status: opts.status });
    const turn = JSON.parse(JSON.parse(body).messages[0].content);
    const message = {
      id: "msg_1",
      type: "message",
      role: "assistant",
      model: "claude-haiku-5-5",
      content: [{ type: "text", text: JSON.stringify(answer(turn)) }],
      stop_reason: opts.stop ?? "end_turn",
      stop_details: null,
      stop_sequence: null,
      usage: { input_tokens: 10, output_tokens: 10 },
    };
    return new Response(JSON.stringify(message), { status: 200, headers: { "content-type": "application/json" } });
  };
  const claude = new Anthropic({ apiKey: "test", fetch, maxRetries: 0, logLevel: "off" }); // pragma: allowlist secret
  return {
    sent,
    taken,
    server: {
      codes: CODES,
      claude,
      take: async (code) => {
        taken.push(code);
        return opts.take ?? true;
      },
    },
  };
}

const body = (over: Record<string, unknown> = {}) =>
  JSON.stringify({ code: "meera-invite-0001", today, text: "gym a few times a week", wants: [], ...over });
const gym = (): ReadReply => ({ items: [wire()] });

describe("POST /api/read", () => {
  it("asks Claude once, as promised, and returns a checked reply", async () => {
    const f = fake(gym);
    const res = await answerRead(body(), f.server);
    expect(res).toEqual({ status: 200, body: gym() });
    const req = JSON.parse(f.sent[0] ?? "{}");
    expect(req.model).toBe("claude-haiku-5-5");
    expect(req.max_tokens).toBe(4000);
    expect(req.output_config.effort).toBe("low");
    expect(req.output_config.format.type).toBe("json_schema");
    expect(req.system).toBe(SYSTEM);
    expect(f.taken).toEqual(["meera-invite-0001"]);
  });

  it("refuses a wrong or missing code before anything else, and never calls Claude", async () => {
    for (const code of ["meera-2", "", "MEERA-INVITE-0001"]) {
      const f = fake(gym);
      expect(await answerRead(body({ code }), f.server)).toEqual({ status: 403, body: { error: "code" } });
      expect(f.sent).toEqual([]);
    }
    const f = fake(gym);
    expect((await answerRead(body(), { ...f.server, codes: "" })).status).toBe(403);
  });

  it("matches codes by digest, every code checked", async () => {
    expect(await matchCode("ravi-invite-0002", CODES)).toBe("ravi-invite-0002");
    expect(await matchCode("ravi", CODES)).toBeNull();
  });

  it("refuses a code shorter than 16 characters unless the request is to localhost", async () => {
    const f = fake(gym);
    const short = { ...f.server, codes: "test" };
    expect((await answerRead(body({ code: "test" }), short)).status).toBe(403);
    expect((await answerRead(body({ code: "test" }), { ...short, local: true })).status).toBe(200);
  });

  it("slows down wrong codes from one address, even when the next one is right", async () => {
    const misses: number[] = [];
    let blocked = false;
    const f = fake(gym);
    const guard = {
      blocked: async () => blocked,
      missed: async () => {
        misses.push(1);
        if (misses.length >= 3) blocked = true;
      },
    };
    for (const code of ["guess-guess-guess-1", "guess-guess-guess-2", "guess-guess-guess-3"])
      expect((await answerRead(body({ code }), { ...f.server, guard })).status).toBe(403);
    expect(await answerRead(body(), { ...f.server, guard })).toEqual({ status: 429, body: { error: "limit" } });
    expect(f.sent).toEqual([]);
    expect(misses.length).toBe(3);
  });

  it("stops reading a body past its cap, chunked or not", async () => {
    let pulled = 0;
    const stream = new ReadableStream<Uint8Array>({
      pull(ctl) {
        pulled++;
        if (pulled > 2000) ctl.close();
        else ctl.enqueue(new Uint8Array(16 * 1024));
      },
    });
    const req = new Request("http://x.test/api/read", { method: "POST", body: stream, duplex: "half" } as RequestInit);
    expect(await readCapped(req, 16 * 1024)).toBeNull();
    expect(pulled).toBeLessThan(10);
    expect(await readCapped(new Request("http://x.test", { method: "POST", body: "hello" }), 16)).toBe("hello");
  });

  it("refuses more than 2 KB of sentence", async () => {
    const f = fake(gym);
    expect(await answerRead(body({ text: "a".repeat(2049) }), f.server)).toEqual({
      status: 413,
      body: { error: "long" },
    });
    expect(f.sent).toEqual([]);
  });

  it("refuses anything the device should have hidden, and counts nothing for it", async () => {
    for (const text of [
      "rent 22000 on the 1st",
      "goa for 28k",
      "call +44 7700 900123",
      "mail ravi.k@example.com",
      "card 4111 1111 1111 1111",
      "pay meera two lakh rupees",
      "rent is twenty two k",
      "spent 99 on lunch",
      "45$ for the book",
      "call meera on nine eight four five zero one two three four five",
    ]) {
      const f = fake(gym);
      expect(await answerRead(body({ text }), f.server), text).toEqual({ status: 422, body: { error: "blocked" } });
      expect(f.sent).toEqual([]);
      expect(f.taken).toEqual([]);
    }
    const f = fake(gym);
    expect((await answerRead(body({ wants: [{ id: "w1", title: "save 40k" }] }), f.server)).status).toBe(422);
  });

  it("holds the daily limit", async () => {
    const f = fake(gym, { take: false });
    expect(await answerRead(body(), f.server)).toEqual({ status: 429, body: { error: "limit" } });
    expect(f.sent).toEqual([]);
  });

  it("never reads a refusal or a cut-off answer as items", async () => {
    for (const stop of ["refusal", "max_tokens"]) {
      expect(await answerRead(body(), fake(gym, { stop }).server)).toEqual({
        status: 502,
        body: { error: "unreadable" },
      });
    }
  });

  it("says unavailable when Claude fails, with nothing from the request in the answer", async () => {
    const res = await answerRead(body(), fake(gym, { status: 500 }).server);
    expect(res).toEqual({ status: 503, body: { error: "unavailable" } });
    const none = await answerRead(body(), { ...fake(gym).server, claude: null });
    expect(none.status).toBe(503);
  });

  it("rejects any reply that is not exactly as promised", async () => {
    const bad: unknown[] = [
      { items: [] },
      { items: [wire({ title: "[[NAME9]] party" })] }, // a placeholder never sent
      { items: [wire({ title: "Rent 22000" })] }, // a figure written out
      { items: [wire({ amount: "28000", direction: "out" })] },
      { items: [wire({ amount: "[[AMT1]]", direction: "out" })] }, // not in the sentence
      { items: [wire({ weekly: null, span: { from: "2027-02-30", to: null } })] },
      { items: [wire({ weekly: null, span: { from: "2027-01-20", to: "2027-01-10" } })] },
      { items: [wire({ weekly: { days: "SSSSSSS", times: null, from: null, until: null } })] },
      { items: [wire({ weekly: { days: "-----S-", times: 2, from: null, until: null } })] },
      { items: [wire({ vague: true })] },
      { items: [wire({ of: "new:0" })] },
      { items: [wire({ of: "w9" })] },
      { items: [{ ...wire(), extra: 1 }] },
      { items: [wire({ hours: 30 })] },
      { items: [wire({ span: { from: "2027-01-10", to: null } })] }, // two kinds of when
      "not json",
    ];
    for (const reply of bad) {
      expect((await answerRead(body(), fake(() => reply).server)).status, JSON.stringify(reply)).toBe(502);
    }
  });
});

describe("the wants that go with a sentence", () => {
  // Planted values in items from mail, a calendar and a file. None of them may go anywhere.
  const planted: Item[] = [
    {
      id: "m1",
      of: null,
      title: "Larkspur Foods bill",
      when: { from: "2027-01-05" },
      yes: true,
      basis: { kind: "mail", note: "Larkspur Foods", on: today },
    },
    {
      id: "c1",
      of: null,
      title: "Family court hearing",
      when: { from: "2027-01-08" },
      yes: true,
      hours: 2,
      basis: { kind: "calendar", note: "Google Calendar", on: today },
    },
    {
      id: "f1",
      of: null,
      title: "Therapy with Dr Kestrel",
      when: { from: "2027-01-09" },
      yes: true,
      hours: 1,
      basis: { kind: "file", note: "family.ics", on: today },
    },
  ];
  const mine: Item[] = [
    {
      id: "t1",
      of: null,
      title: "Pottery shop opening",
      when: { from: "2027-02-28" },
      yes: true,
      basis: { kind: "said", note: "your sentence", on: today },
    },
    { id: "t2", of: null, title: "Goa trip", when: null, yes: false },
    { id: "t3", of: "t1", title: "Shop hours", when: { rule: { days: "-----S-", from: today } }, yes: true },
    {
      id: "t4",
      of: null,
      title: "In the bank",
      when: { from: today },
      yes: true,
      have: true,
      amount: 5,
      basis: { kind: "said", note: "your sentence", on: today },
    },
  ];

  it("are only wants the person typed or placed, never anything from mail, a calendar or a file", () => {
    expect(wantsOf([...planted, ...mine]).map((w) => w.id)).toEqual(["t1", "t2"]);
    const out = JSON.stringify(hide("long runs till the race", [...planted, ...mine]).body);
    for (const v of ["Larkspur", "Family court", "hearing", "Kestrel", "Therapy", "family.ics"])
      expect(out).not.toContain(v);
    expect(out).toContain("shop opening");
  });

  it("stay out after a hand has moved or renamed them", () => {
    const moved = planted.map((i) => ({
      ...i,
      basis: i.basis && { ...i.basis, kind: "said" as const, born: "mail" as const },
    }));
    expect(wantsOf([...moved, ...mine]).map((w) => w.id)).toEqual(["t1", "t2"]);
  });
});

describe("read, end to end", () => {
  // The device talks to the server through this fetch; the server talks to a fake Claude.
  function wired(f: Fake) {
    const outgoing: string[] = [];
    const fetch = async (_url: unknown, init?: RequestInit) => {
      const raw = String(init?.body ?? "");
      outgoing.push(raw);
      const a = await answerRead(raw, f.server);
      return new Response(JSON.stringify(a.body), { status: a.status });
    };
    return { fetch: fetch as typeof globalThis.fetch, outgoing };
  }
  const items: Item[] = [
    { id: "race-7f3", of: null, title: "Half marathon with Priya", when: { from: "2027-02-21" }, yes: true },
  ];
  const ctx = {
    today,
    items,
    id: (() => {
      let n = 0;
      return () => `n${n++}`;
    })(),
  };

  it("never lets planted values leave, and puts them back on the device", async () => {
    const text =
      "Goa with Ravi Kumar 15-17 Jan, ₹28,500. Card 4111 1111 1111 1111, a/c 50100123456789, call +44 7700 900123 or 98765 43210, mail ravi.k@example.com";
    const f = fake((turn) => {
      const names = turn.text.match(/\[\[NAME\d\]\]/g) ?? [];
      const amt = turn.text.match(/\[\[AMT\d\]\]/)?.[0] ?? null;
      return {
        items: [
          wire({
            title: `${names[0]} with ${names[1]}`,
            weekly: null,
            span: { from: "2027-01-15", to: "2027-01-17" },
            hours: null,
            flexible: false,
            amount: amt,
            direction: "out",
          }),
        ],
      };
    });
    const w = wired(f);
    const res = await read(text, ctx, { send: true, code: "meera-invite-0001", fetch: w.fetch });
    const all = [...w.outgoing, ...f.sent].join("\n");
    for (const v of ["Ravi", "Kumar", "Priya", "28,500", "ravi.k", "example.com", "race-7f3"])
      expect(all).not.toContain(v);
    const digits = all.replace(/\D/g, "");
    for (const v of ["28500", "4111111111111111", "50100123456789", "447700900123", "9876543210"])
      expect(digits).not.toContain(v);
    expect(res.kind).toBe("read");
    if (res.kind !== "read") return;
    expect(res.reading.read).toBe("claude");
    expect(res.reading.proposed[0]?.item).toMatchObject({
      title: "Goa with Ravi Kumar",
      amount: -28500,
      when: { from: "2027-01-15", to: "2027-01-17" },
    });
    // The screen can show exactly what left, and what each hidden stretch stands for.
    expect(res.segments.map((s) => s.text).join("")).toBe(JSON.parse(w.outgoing[0] ?? "{}").text);
    expect(res.segments.find((s) => s.real === "Ravi Kumar")?.why).toBe("name");
  });

  it("reads on the device first, and sends nothing", async () => {
    const w = wired(fake(gym));
    const res = await read("gym 3x a week", ctx, { send: true, code: "meera-invite-0001", fetch: w.fetch });
    expect(res.kind).toBe("read");
    expect(w.outgoing).toEqual([]);
  });

  it("shows the copy and waits when the device cannot read it", async () => {
    const w = wired(fake(gym));
    const res = await read("pottery a few evenings a week", ctx, { send: false, fetch: w.fetch });
    expect(res.kind).toBe("unsent");
    expect(w.outgoing).toEqual([]);
  });

  it("hides a word the person tapped, wherever it appears", async () => {
    const f = fake(gym);
    const w = wired(f);
    await read("secret project a few evenings a week", ctx, {
      send: true,
      code: "meera-invite-0001",
      fetch: w.fetch,
      hidden: ["secret project"],
    });
    expect(w.outgoing.join()).not.toContain("secret project");
  });

  it("links to a want by a stand-in id, and maps it back", async () => {
    const f = fake((turn) => ({ items: [wire({ title: "Long runs", of: turn.wants[0]?.id ?? null })] }));
    const res = await read("long runs a few times a week", ctx, {
      send: true,
      code: "meera-invite-0001",
      fetch: wired(f).fetch,
    });
    expect(res.kind === "read" && res.reading.proposed[0]?.item.of).toBe("race-7f3");
  });

  it("passes on the server's reason", async () => {
    const res = await read("gym a few times a week", ctx, { send: true, code: "nope", fetch: wired(fake(gym)).fetch });
    expect(res).toMatchObject({ kind: "error", error: "code" });
    const lim = await read("gym a few times a week", ctx, {
      send: true,
      code: "meera-invite-0001",
      fetch: wired(fake(gym, { take: false })).fetch,
    });
    expect(lim).toMatchObject({ kind: "error", error: "limit" });
    const down = await read("gym a few times a week", ctx, {
      send: true,
      code: "meera-invite-0001",
      fetch: async () => {
        throw new Error("offline");
      },
    });
    expect(down).toMatchObject({ kind: "error", error: "unavailable" });
  });
});
