// The device tool loop end to end with a mocked Claude: nothing that leaves carries a canary, and
// answers come back rehydrated.
import { describe, expect, it } from "vitest";
import { canaryStats, inspect, mockFetch, QUESTIONS } from "../src/bench.ts";
import { countCanaries } from "../src/canary.ts";
import { Conversation } from "../src/turn.ts";
import { loadedCache } from "./helpers.ts";

describe("on-device turn", () => {
  it("answers the three questions; outgoing bodies carry placeholders, never canaries", async () => {
    const { cache, expected } = await loadedCache();
    const sent: string[] = [];
    const recording: typeof fetch = async (url, init) => {
      sent.push(String(init?.body));
      return mockFetch(url, init);
    };
    const conv = new Conversation(expected.today);
    const deps = { fetch: recording, url: "mock://claude", runTool: (n: string, i: unknown) => cache.runTool(n, i), inspect };

    const food = await conv.turn(QUESTIONS.food, deps);
    expect(food.text).toContain(`₹${(expected.spendThisYearPaise.food! / 100).toFixed(2)}`);
    expect(food.timings.rounds).toBe(2);

    const focus = await conv.turn(QUESTIONS.focus, deps);
    expect(focus.text).toContain(`${Math.round((expected.focusTodayMinutes / 60) * 10) / 10} hours`);
    // The biggest block today is the PAN canary session: masked on the way out, restored on the way back.
    expect(focus.text).toContain("BQKPR4821K");

    const tasks = await conv.turn(QUESTIONS.tasks, deps);
    expect(tasks.text).toContain(`${expected.openTasks} open tasks`);

    expect(sent.length).toBe(6);
    for (const body of sent) expect(countCanaries(body)).toBe(0);
    expect(sent.some((b) => b.includes("[[DOC:pan]]"))).toBe(true);
    expect(canaryStats.plainWithCanaries).toBeGreaterThan(0);
    expect(canaryStats.maskedWithCanaries).toBe(0);
    expect(conv.session.flags.filter((f) => f.kind === "unknown_placeholder")).toHaveLength(0);
  });
});
