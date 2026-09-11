/// <reference types="vitest" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://localhost:8000",
    },
  },
  test: {
    globals: true,
    // happy-dom is several times cheaper to construct per test file than jsdom,
    // which dominates this suite's runtime. Files that need jsdom semantics opt
    // back in with a `// @vitest-environment jsdom` docblock.
    environment: "happy-dom",
    setupFiles: "./src/test-setup.ts",
  },
});
