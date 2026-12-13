// Shared scope for the app-wide `no-raw-interactive` rule.
// src/ui is where the primitives live (raw elements are the point there);
// tests and the test setup legitimately render raw elements.
export const rawInteractiveFiles = ["src/**/*.{ts,tsx}"];
export const rawInteractiveIgnores = [
  "src/ui/**",
  "src/__tests__/**",
  "src/**/*.test.{ts,tsx}",
  "src/test-setup.ts",
];
