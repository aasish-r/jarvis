import type { Env as VaultEnv } from "../src/vault";
declare global {
  namespace Cloudflare {
    interface Env extends VaultEnv {
      TEST_FCM_PUBLIC_JWK: string;
    }
  }
}
export {};
