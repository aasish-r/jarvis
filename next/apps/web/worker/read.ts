import { type Env, json } from "./env.ts";
export async function read(_req: Request, _env: Env): Promise<Response> {
  return json(503, { error: "unavailable" });
}
