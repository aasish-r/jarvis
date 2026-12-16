import type { Env as ChatEnv } from "../src/index";
declare global {
  namespace Cloudflare {
    interface Env extends ChatEnv {}
  }
}
export {};
