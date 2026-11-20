import { defineConfig, devices } from "@playwright/test";
import { existsSync } from "node:fs";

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

export default defineConfig({
  testDir: "e2e/journeys",
  // Not `*.spec.ts`: vitest would pick those up.
  testMatch: /.*\.journey\.ts/,
  fullyParallel: true,
  workers: 4,
  retries: 1,
  reporter: [["html", { outputFolder: "playwright-report", open: "never" }]],
  use: {
    baseURL,
    trace: "on-first-retry",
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
      use: {
        ...devices["Desktop Chrome"],
        storageState: "e2e/.auth/state.json",
      },
      dependencies: ["setup"],
    },
  ],
});
