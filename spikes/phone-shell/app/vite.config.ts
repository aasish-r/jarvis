import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

// The app is served from https://localhost inside the Capacitor shell, so a relative base works everywhere.
export default defineConfig({
  root: fileURLToPath(new URL(".", import.meta.url)),
  base: "./",
  build: { outDir: "dist", emptyOutDir: true, target: "es2022" },
  worker: { format: "es" },
  optimizeDeps: { exclude: ["@sqlite.org/sqlite-wasm"] },
  server: { port: 5173, strictPort: true },
  preview: { port: 4173, strictPort: true, host: "127.0.0.1" },
});
