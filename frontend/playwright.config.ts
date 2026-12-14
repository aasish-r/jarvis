import { defineConfig, devices } from "@playwright/test";
import { existsSync } from "node:fs";
import { ACCOUNT_TIMEZONE, STATE_FILE } from "./e2e/support";

// Load the local credentials file when present (CI passes secrets through the
// environment instead).
const localEnv = "e2e/.env.e2e.local";
if (existsSync(localEnv)) process.loadEnvFile(localEnv);

const STAGING_URL = "https://staging.jarvis-assist.help";
const baseURL = process.env.E2E_BASE_URL || STAGING_URL;

// Hard guard (allowlist): the suite creates and deletes data, so it only runs
// against staging or a local server.
const ALLOWED_HOSTS = ["staging.jarvis-assist.help", "localhost", "127.0.0.1"];
const host = new URL(baseURL).hostname.replace(/\.$/, "").toLowerCase();
if (!ALLOWED_HOSTS.includes(host) && !host.endsWith(".localhost")) {
  throw new Error(
    `Refusing to run e2e against a non-allowlisted host (${host}). Allowed hosts: staging.jarvis-assist.help, localhost, 127.0.0.1, *.localhost.`,
  );
}

// The specs' own date math ("today", "this Monday") runs on the account's day,
// like the browser below (see ACCOUNT_TIMEZONE). Workers inherit it.
process.env.TZ = ACCOUNT_TIMEZONE;

// Journeys that talk to Jarvis. The account has one Conversation, so two of them
// at once read and tap each other's turns, and the model answers with the other
// journey's messages in its history. They run one at a time in the
// `conversation` project, beside the rest, and each starts from an empty thread
// (`startFromEmptyConversation` in e2e/support.ts). A new journey that sends a
// message to Jarvis belongs in this list.
const CONVERSATION_JOURNEYS =
  /(06-assistant|08-private-facts|12-settings-revamp|13-health-page|14-focus-page|14-money-after-salary)\.journey\.ts$/;

export default defineConfig({
  testDir: "e2e/journeys",
  // Not `*.spec.ts`: vitest would pick those up.
  testMatch: /.*\.journey\.ts/,
  fullyParallel: true,
  workers: 4,
  retries: 1,
  // Staging is one small VM serving four workers and the Assistant's turns: a
  // page that loads a dozen API calls can take over 5 s (the default) to show
  // its first figure (Money's overview, 5.5 s, 13 Dec 2026).
  expect: { timeout: 10_000 },
  reporter: [["html", { outputFolder: "playwright-report", open: "never" }]],
  use: {
    baseURL,
    timezoneId: ACCOUNT_TIMEZONE,
    // Traces record the Authorization header, and CI reports are downloadable
    // by anyone on this public repo.
    trace: process.env.CI ? "off" : "on-first-retry",
    screenshot: "only-on-failure",
    video: "retain-on-failure",
  },
  projects: [
    {
      name: "setup",
      testDir: "e2e",
      testMatch: /auth\.setup\.ts/,
      teardown: "teardown",
      // The setup handles the bearer token: never record it.
      retries: 0,
      use: { trace: "off", video: "off", screenshot: "off" },
    },
    {
      // Resets the shared account's conversation after the journeys finish.
      name: "teardown",
      testDir: "e2e",
      testMatch: /auth\.teardown\.ts/,
      retries: 0,
      use: { trace: "off", video: "off", screenshot: "off" },
    },
    {
      name: "chromium",
      testIgnore: CONVERSATION_JOURNEYS,
      use: {
        ...devices["Desktop Chrome"],
        storageState: STATE_FILE,
      },
      dependencies: ["setup"],
    },
    {
      name: "conversation",
      testMatch: CONVERSATION_JOURNEYS,
      workers: 1,
      use: {
        ...devices["Desktop Chrome"],
        storageState: STATE_FILE,
      },
      dependencies: ["setup"],
    },
  ],
});
