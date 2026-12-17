import { defineConfig } from "vitest/config";
export default defineConfig({
  test: {
    include: ["packages/*/test/**/*.test.ts", "apps/*/test/**/*.test.{ts,tsx}", "apps/*/src/**/*.test.{ts,tsx}"],
    maxWorkers: 2,
  },
});
