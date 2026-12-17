export interface Env {
  ASSETS: Fetcher;
  VAULT: DurableObjectNamespace;
  LIMITS: DurableObjectNamespace;
  ANTHROPIC_API_KEY?: string;
  /** Comma separated. Empty: nobody can send a sentence or keep a vault. */
  INVITE_CODES?: string;
  GOOGLE_CLIENT_ID: string;
  DAILY_READS: string;
}
export const json = (status: number, body: unknown): Response =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store" },
  });
