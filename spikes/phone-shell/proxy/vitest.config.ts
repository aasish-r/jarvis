import { fileURLToPath } from "node:url";
import { cloudflareTest } from "@cloudflare/vitest-plugin";
import { defineConfig } from "vitest/config";

export default defineConfig({
  root: fileURLToPath(new URL(".", import.meta.url)),
  plugins: [
    cloudflareTest({
      wrangler: { configPath: "./wrangler.jsonc" },
      miniflare: {
        bindings: {
          SPIKE_TOKEN: "test-spike-token", // pragma: allowlist secret
          ANTHROPIC_API_KEY: "test-anthropic-key", // pragma: allowlist secret
          ANTHROPIC_URL: "https://anthropic.test/v1/messages",
        },
      },
    }),
  ],
  test: { include: ["test/**/*.test.ts"] },
});
