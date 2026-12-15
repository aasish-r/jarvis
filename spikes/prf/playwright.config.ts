import { defineConfig } from "@playwright/test";

const PORT = 8788;
// Fresh Durable Object state per run. Not under test-results/ (Playwright wipes it), and not removed from this
// file: the config is re-imported by every test worker while the server is already running.
const STATE = ".wrangler/e2e-state";

export default defineConfig({
  testDir: "e2e",
  timeout: 60_000,
  workers: 1,
  reporter: "list",
  use: { baseURL: `http://localhost:${PORT}`, browserName: "chromium", trace: "off" },
  webServer: {
    command: `rm -rf ${STATE} && npx wrangler dev --port ${PORT} --persist-to ${STATE}`,
    url: `http://localhost:${PORT}/`,
    reuseExistingServer: false,
    timeout: 60_000,
    stdout: "ignore",
  },
});
