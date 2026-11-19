import { defineConfig, devices } from "@playwright/test";
import { existsSync } from "node:fs";

// Load the local credentials file when present (CI passes secrets through the
// environment instead).
const localEnv = "e2e/.env.e2e.local";
if (existsSync(localEnv)) process.loadEnvFile(localEnv);

const STAGING_URL = "https://staging.jarvis-assist.help";
const baseURL = process.env.E2E_BASE_URL || STAGING_URL;

// Hard guard: the suite creates and deletes data and must never touch prod.
const host = new URL(baseURL).hostname;
if (host === "jarvis-assist.help" || host === "www.jarvis-assist.help") {
  throw new Error(
    `Refusing to run e2e against production (${host}). Use staging or a local server.`,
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
