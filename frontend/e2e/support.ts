import { readFileSync } from "node:fs";
import { expect, type APIRequestContext, type Page } from "@playwright/test";

/**
 * The staging test account's timezone (the app's default). The web app takes
 * "today" from the browser's clock and the server takes it from the account, so
 * the configs run the browser (`timezoneId`) and the specs' own date math (`TZ`)
 * in this zone. In any other zone every date-keyed check breaks for the hours
 * the two calendars disagree (18:30-24:00 UTC for India). The setup project
 * fails fast when the account's day is not this zone's day.
 */
export const ACCOUNT_TIMEZONE = process.env.E2E_TIMEZONE || "Asia/Kolkata";

/** Where the setup project saves the signed-in session. */
export const STATE_FILE = "e2e/.auth/state.json";

/** Baseline data the setup project seeds. Names are fixed so re-runs match. */
export const SEED = {
  goal: "E2E seed goal",
  task: "E2E seed task",
  journal: "E2E seed journal entry.",
} as const;

export function requireCredentials(): { email: string; password: string } {
  const email = process.env.E2E_EMAIL;
  const password = process.env.E2E_PASSWORD;
  if (!email || !password) {
    throw new Error(
      "E2E_EMAIL and E2E_PASSWORD are required (see e2e/.env.e2e.local).",
    );
  }
  return { email, password };
}

/** Collects console errors and uncaught page errors for one page. */
export function watchErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    const text = m.text();
    // Network failures of third-party or aborted requests are not app bugs.
    if (/Failed to load resource|net::ERR_/.test(text)) return;
    errors.push(`console: ${text}`);
  });
  return errors;
}

/** The app shell is up: top navigation is visible. */
export async function expectShell(page: Page) {
  await expect(page.getByRole("navigation").first()).toBeVisible();
}

/** Every `pending_action_id` string anywhere in a conversation payload. */
function pendingActionIds(value: unknown, found = new Set<string>()) {
  if (Array.isArray(value)) {
    for (const item of value) pendingActionIds(item, found);
  } else if (value && typeof value === "object") {
    for (const [key, item] of Object.entries(value)) {
      if (key === "pending_action_id" && typeof item === "string" && item) {
        found.add(item);
      } else {
        pendingActionIds(item, found);
      }
    }
  }
  return found;
}

/**
 * Leaves the shared test account's conversation empty: rejects every pending
 * confirmation the conversation carries (rejecting discards the staged action,
 * so nothing is deleted), then clears the thread. A leftover Assistant view or
 * confirmation otherwise takes over the home screen and breaks later runs.
 * `request` must already target the app's origin (its baseURL).
 */
export async function resetConversation(
  request: APIRequestContext,
  token: string,
): Promise<void> {
  const headers = { Authorization: `Bearer ${token}` };
  const res = await request.get("/api/conversation", { headers });
  expect(res.ok(), `GET /api/conversation: ${res.status()}`).toBeTruthy();
  for (const id of pendingActionIds(await res.json())) {
    const reject = await request.post(
      `/api/conversation/pending-actions/${encodeURIComponent(id)}/reject`,
      { headers },
    );
    // 404: already approved, rejected or expired. Nothing left to discard.
    expect(
      reject.ok() || reject.status() === 404,
      `reject pending action: ${reject.status()}`,
    ).toBeTruthy();
  }
  const clear = await request.post("/api/conversation/clear", { headers });
  expect(
    clear.ok(),
    `POST /api/conversation/clear: ${clear.status()}`,
  ).toBeTruthy();
}

/**
 * `test.beforeEach` for the journeys that talk to Jarvis. The account has one
 * Conversation, so those journeys run one at a time (the `conversation` project
 * in playwright.config.ts), and each starts from an empty thread: it never reads
 * or taps another journey's turn, and the model never answers with another
 * journey's messages in its history.
 */
export async function startFromEmptyConversation({
  request,
}: {
  request: APIRequestContext;
}): Promise<void> {
  await resetConversation(request, savedToken(STATE_FILE));
}

/** The bearer token the setup project saved in its storage state file. */
export function savedToken(stateFile: string): string {
  const state = JSON.parse(readFileSync(stateFile, "utf8")) as {
    origins: { localStorage: { name: string; value: string }[] }[];
  };
  const token = state.origins
    .flatMap((o) => o.localStorage)
    .find((e) => e.name === "jarvis_token")?.value;
  if (!token) throw new Error(`No jarvis_token in ${stateFile}.`);
  return token;
}
