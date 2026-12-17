import { DurableObject } from "cloudflare:workers";
import type { Env } from "./env.ts";
/** Counts per invite code per day. Holds numbers only. */
export class Limits extends DurableObject<Env> {}
