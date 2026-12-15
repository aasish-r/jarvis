import { defineConfig } from "@playwright/test";

export const PORT = 8790;
export const TOKEN = "t7-test-token";
// Fresh Durable Object state per run (kept out of test-results/, which Playwright wipes).
const STATE = ".wrangler/e2e-state";

export default defineConfig({
  testDir: "e2e",
  timeout: 120_000,
  workers: 1,
  reporter: "list",
  use: { trace: "off" },
  // The unchanged T2 spike Worker (via test-worker/entry.ts, which only mocks Anthropic), run locally.
  webServer: {
    command: `rm -rf ${STATE} && npx wrangler dev -c test-worker/wrangler.jsonc --port ${PORT} --persist-to ${STATE} --var SPIKE_TOKEN:${TOKEN} --var ANTHROPIC_API_KEY:test-key`,
    url: `http://127.0.0.1:${PORT}/v1/spike/u/probe/jobs/ready`,
    reuseExistingServer: false,
    timeout: 90_000,
    stdout: "ignore",
    stderr: "pipe",
    gracefulShutdown: { signal: "SIGTERM", timeout: 5000 },
  },
});
