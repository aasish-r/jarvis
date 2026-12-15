// Runs tests INSIDE workerd (2026-12-08, via @cloudflare/vitest-plugin's Miniflare):
//  - "workerd-modern": with the webcrypto_modern_algorithms flag (native path);
//  - "workerd-default": without it (no native KEM/ChaCha: noble fallback, and 'native' fails closed).
import { cloudflareTest } from '@cloudflare/vitest-plugin';
import { defineConfig } from 'vitest/config';

const project = (name: string, flags: string[], include: string[]) => ({
  plugins: [cloudflareTest({ miniflare: { compatibilityDate: '2026-12-08', compatibilityFlags: ['nodejs_compat', ...flags] } })],
  test: { name, include, testTimeout: 120_000 },
});

export default defineConfig({
  test: {
    projects: [
      project('workerd-modern', ['webcrypto_modern_algorithms'], ['test/unit.test.ts', 'test-workerd/modern.test.ts']),
      project('workerd-default', [], ['test-workerd/default.test.ts']),
    ],
  },
});
