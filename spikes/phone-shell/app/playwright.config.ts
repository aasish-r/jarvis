import { fileURLToPath } from "node:url";
import { defineConfig } from "@playwright/test";

const shell = fileURLToPath(new URL("..", import.meta.url));
export const PROXY = "http://127.0.0.1:8787";
export const PROXY_TOKEN = "e2e-spike-token"; // pragma: allowlist secret (local e2e only)

export default defineConfig({
  testDir: "e2e",
  fullyParallel: false,
  workers: 1,
  timeout: 300_000,
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:4173",
    browserName: "chromium",
    headless: true,
    viewport: { width: 412, height: 915 }, // Pixel 7 CSS viewport
  },
  webServer: [
    { command: "npx vite preview --config app/vite.config.ts", cwd: shell, url: "http://127.0.0.1:4173", reuseExistingServer: false },
    { command: "node --experimental-transform-types --no-warnings app/e2e/mock-anthropic.ts", cwd: shell, url: "http://127.0.0.1:8788/stats", reuseExistingServer: false },
    {
      command:
        "npx wrangler dev --config proxy/wrangler.jsonc --ip 127.0.0.1 --port 8787 --show-interactive-dev-session=false " +
        `--var ANTHROPIC_URL:http://127.0.0.1:8788/v1/messages --var SPIKE_TOKEN:${PROXY_TOKEN} --var ANTHROPIC_API_KEY:e2e-fake-key`,
      cwd: shell,
      url: `${PROXY}/health`,
      reuseExistingServer: false,
      env: { WRANGLER_SEND_METRICS: "false" },
      timeout: 120_000,
    },
  ],
});
