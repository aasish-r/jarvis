import { DurableObject } from "cloudflare:workers";
import { type Env, json } from "./env.ts";
export class Vault extends DurableObject<Env> {}
export async function vault(_req: Request, _env: Env): Promise<Response> {
  return json(503, { error: "unavailable" });
}
