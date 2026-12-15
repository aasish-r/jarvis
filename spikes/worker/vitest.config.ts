import { generateKeyPairSync } from "node:crypto";
import { cloudflareTest } from "@cloudflare/vitest-pool-workers";
import { defineConfig } from "vitest/config";

// Throwaway RSA key for a fake service account, generated per run: never a real secret.
const { privateKey, publicKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
const serviceAccount = {
  type: "service_account",
  project_id: "jarvis-spike-test",
  client_email: "fcm-sender@jarvis-spike-test.iam.gserviceaccount.com",
  private_key: privateKey.export({ type: "pkcs8", format: "pem" }).toString(),
  token_uri: "https://oauth2.googleapis.com/token",
};

export default defineConfig({
  plugins: [
    cloudflareTest({
      wrangler: { configPath: "./wrangler.jsonc" },
      miniflare: {
        bindings: {
          SPIKE_TOKEN: "test-spike-token", // pragma: allowlist secret
          ANTHROPIC_API_KEY: "test-anthropic-key", // pragma: allowlist secret
          FCM_SERVICE_ACCOUNT: JSON.stringify(serviceAccount),
          TEST_FCM_PUBLIC_JWK: JSON.stringify(publicKey.export({ format: "jwk" })),
        },
      },
    }),
  ],
});
