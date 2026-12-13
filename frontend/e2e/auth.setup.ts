import { expect, test as setup } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import {
  ACCOUNT_TIMEZONE,
  SEED,
  STATE_FILE,
  requireCredentials,
  resetConversation,
} from "./support";

/** Local calendar date, as the app computes "today" (src/lib/dates.ts). */
function localIso(d: Date): string {
  return [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, "0"),
    String(d.getDate()).padStart(2, "0"),
  ].join("-");
}

// Logs in through the API, stores the session token where the app reads it
// (localStorage "jarvis_token"), resets the conversation and seeds baseline
// data idempotently.
setup("sign in and seed baseline data", async ({ playwright, baseURL }) => {
  const { email, password } = requireCredentials();
  const api = await playwright.request.newContext({ baseURL });

  const login = await api.post("/api/auth/login", {
    data: { email, password },
  });
  expect(login.ok(), `login failed: ${login.status()}`).toBeTruthy();
  const { token } = (await login.json()) as { token: string };
  const headers = { Authorization: `Bearer ${token}` };

  // The account is shared with exploration testers: a leftover Assistant view
  // or pending confirmation would take over the home screen and break journeys.
  await resetConversation(api, token);

  // Goal: create only when no goal with the seed name exists.
  const goals = (await (await api.get("/api/goals", { headers })).json()) as {
    name: string;
  }[];
  if (!goals.some((g) => g.name === SEED.goal)) {
    const res = await api.post("/api/goals", {
      headers,
      data: { name: SEED.goal, description: "Seeded for e2e journeys." },
    });
    expect(res.ok()).toBeTruthy();
  }

  // Task: same rule, matched by title across open tasks.
  const tasks = (await (await api.get("/api/tasks", { headers })).json()) as {
    title: string;
  }[];
  if (!tasks.some((t) => t.title === SEED.task)) {
    const res = await api.post("/api/tasks", {
      headers,
      data: { title: SEED.task },
    });
    expect(res.ok()).toBeTruthy();
  }

  // The account's day (the server's "today") must be the browser's day, or
  // date-keyed journeys fail only in the hours the two calendars disagree.
  const before = localIso(new Date());
  const day = await api.get("/api/planner/day", { headers });
  expect(day.ok(), `GET /api/planner/day: ${day.status()}`).toBeTruthy();
  const today = ((await day.json()) as { date: string }).date;
  expect(
    [before, localIso(new Date())],
    `The account's day is ${today}, but in ${ACCOUNT_TIMEZONE} it is ${before}: ` +
      "set E2E_TIMEZONE to the test account's timezone.",
  ).toContain(today);

  // Journal: one entry per date, so a PUT is naturally idempotent.
  const journal = await api.put(`/api/journal/${today}`, {
    headers,
    data: { text: SEED.journal },
  });
  expect(journal.ok()).toBeTruthy();

  mkdirSync("e2e/.auth", { recursive: true });
  await api.dispose();

  // Write the storage state directly, so the token never passes through
  // page.evaluate arguments (and so never lands in a trace).
  const origin = new URL(baseURL ?? "").origin;
  writeFileSync(
    STATE_FILE,
    JSON.stringify({
      cookies: [],
      origins: [
        { origin, localStorage: [{ name: "jarvis_token", value: token }] },
      ],
    }),
  );
});
