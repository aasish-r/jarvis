import { defineConfig, devices } from "@playwright/test";
import { existsSync } from "node:fs";
import { resolve } from "node:path";

const localEnv = resolve(import.meta.dirname, "../.env.e2e.local");
if (existsSync(localEnv)) process.loadEnvFile(localEnv);

const baseURL =
  process.env.E2E_BASE_URL || "https://staging.jarvis-assist.help";
const ALLOWED_HOSTS = ["staging.jarvis-assist.help", "localhost", "127.0.0.1"];
const host = new URL(baseURL).hostname.replace(/\.$/, "").toLowerCase();
if (!ALLOWED_HOSTS.includes(host) && !host.endsWith(".localhost")) {
  throw new Error(
    `Refusing to explore a non-allowlisted host (${host}). Allowed hosts: staging.jarvis-assist.help, localhost, 127.0.0.1, *.localhost.`,
  );
}

// Run on the account's day, like the journeys. Keep in step with
// ACCOUNT_TIMEZONE in ../support.ts: importing it here would load support.ts as
// an ES module while the config loads, and the specs (outside frontend/, so
// CommonJS) then fail to load helpers.ts, which imports support.ts.
const ACCOUNT_TIMEZONE = process.env.E2E_TIMEZONE || "Asia/Kolkata";
process.env.TZ = ACCOUNT_TIMEZONE;

const mission = process.env.EXPLORE_MISSION ?? ".scratch/explore";
const specName = process.env.EXPLORE_SPEC ?? "spec";

// One worker, one browser process per invocation. Evidence goes to the mission
// folder; Playwright's own output stays in a per-spec directory so parallel
// explorers never share files.
export default defineConfig({
  testDir: process.env.EXPLORE_SPEC_DIR ?? ".",
  testMatch: `${specName}.spec.ts`,
  workers: 1,
  retries: 0,
  // Assistant replies are slow; a timeout mid-spec skips the spec's own
  // cleanup, so leave room for it.
  timeout: 120_000,
  reporter: [["list"]],
  outputDir: resolve(mission, "explore", `.results-${specName}`),
  use: {
    ...devices["Desktop Chrome"],
    baseURL,
    timezoneId: ACCOUNT_TIMEZONE,
    viewport: { width: 1280, height: 800 },
    headless: true,
    storageState: resolve(import.meta.dirname, "../.auth/state.json"),
    trace: "off",
  },
});
