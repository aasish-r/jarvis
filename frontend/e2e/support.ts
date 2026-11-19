import { expect, type Page } from "@playwright/test";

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
