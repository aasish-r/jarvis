// Journeys for the acceptance criteria of the first build, against a local `wrangler dev` serving `dist`.
// One worker, one browser at a time (the machine is small). Each journey runs at phone and desktop size.
import { existsSync, readdirSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { defineConfig, devices } from "@playwright/test";

/** The newest chromium already on this machine, when the one Playwright expects was not downloaded. */
function installedChromium(): string | undefined {
  if (process.env.E2E_CHROMIUM) return process.env.E2E_CHROMIUM;
  const root = join(homedir(), ".cache", "ms-playwright");
  if (!existsSync(root)) return undefined;
  const found = readdirSync(root)
    .filter((d) => /^chromium_headless_shell-\d+$/.test(d))
    .sort((a, b) => Number(b.split("-")[1]) - Number(a.split("-")[1]))
    .map((d) => join(root, d, "chrome-headless-shell-linux64", "chrome-headless-shell"))
    .find((p) => existsSync(p));
  return found;
}
const executablePath = installedChromium();

const url = process.env.E2E_URL ?? "http://localhost:8802";

export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 60_000,
  expect: { timeout: 8_000 },
  reporter: [["list"]],
  use: {
    baseURL: url,
    trace: "off",
    screenshot: "only-on-failure",
    serviceWorkers: "block",
    launchOptions: executablePath ? { executablePath } : {},
    // Same day for every run, so the sample and the weeks never move under a journey.
    locale: "en-IN",
    timezoneId: "Asia/Kolkata",
  },
  projects: [
    {
      name: "phone",
      use: { ...devices["Pixel 7"], browserName: "chromium", hasTouch: true, isMobile: true },
    },
    { name: "desktop", use: { browserName: "chromium", viewport: { width: 1280, height: 800 } } },
  ],
});
