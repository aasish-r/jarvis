import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { resetConversation, savedToken } from "../support";

export { expect, test };

// Specs live outside frontend/ and load this file as CommonJS, so no
// import.meta here: the saved sign-in path comes from the config's storageState.
function stateFile(): string {
  const state = test.info().project.use.storageState;
  if (typeof state !== "string") {
    throw new Error("The explore config must set storageState to a file path.");
  }
  return state;
}

/**
 * Auth headers for the shared test account, for API cleanup of data a spec
 * created. Delete it in `finally`, so a failed or timed-out step still cleans up:
 *
 *   test("S1: ...", async ({ page, request }) => {
 *     const name = `S1 goal ${Date.now().toString(36)}`;
 *     let goalId: string | undefined;
 *     try {
 *       const res = await request.post("/api/goals", {
 *         headers: authHeaders(),
 *         data: { name },
 *       });
 *       goalId = ((await res.json()) as { id: string }).id;
 *       // ...act and assert through the UI...
 *     } finally {
 *       if (goalId) {
 *         await request.delete(`/api/goals/${goalId}`, { headers: authHeaders() });
 *       }
 *     }
 *   });
 */
export function authHeaders(): { Authorization: string } {
  return { Authorization: `Bearer ${savedToken(stateFile())}` };
}

// The account is shared with the journeys and other testers. After every spec,
// pass or fail, reject any pending confirmation and clear the conversation.
test.afterEach(async ({ request }) => {
  await resetConversation(request, savedToken(stateFile()));
});

/**
 * Saves a JPEG (quality 60, viewport 1280x800) to
 * `<missionDir>/evidence/s<N>-<name>.jpg`. `s<N>` comes from the spec file name.
 * `name` is the step: short, lowercase, hyphenated ("after-save").
 * Returns the path so the report can cite it.
 */
export async function shot(page: Page, name: string): Promise<string> {
  const mission = process.env.EXPLORE_MISSION;
  const spec = process.env.EXPLORE_SPEC ?? "s0";
  if (!mission) {
    throw new Error("EXPLORE_MISSION is not set; run via `npm run explore`.");
  }
  const dir = resolve(mission, "evidence");
  mkdirSync(dir, { recursive: true });
  const step = name.replace(/[^a-z0-9-]+/gi, "-");
  const path = resolve(dir, `${spec}-${step}.jpg`);
  await page.screenshot({ path, type: "jpeg", quality: 60 });
  return path;
}
