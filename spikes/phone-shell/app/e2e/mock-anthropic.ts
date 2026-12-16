// Mock Anthropic upstream for the e2e proxy path: answers with mockClaude, checks the proxy added the
// server-held key, and counts canaries in what reached it (GET /stats). Run with
// node --experimental-transform-types app/e2e/mock-anthropic.ts
import { readFileSync } from "node:fs";
import { createServer } from "node:http";
import { mockClaude } from "../src/mock-claude.ts";

const port = Number(process.env.MOCK_PORT ?? 8788);
const corpus = JSON.parse(readFileSync(new URL("../../../contracts/canaries.json", import.meta.url), "utf8"));
const flat = (v: unknown): string[] => (typeof v === "string" ? [v] : Array.isArray(v) ? v.flatMap(flat) : v && typeof v === "object" ? Object.values(v).flatMap(flat) : []);
const canaries = [...flat(corpus.never_send), ...flat(corpus.pseudonymise)].map((c) => c.toLowerCase());
const stats = { requests: 0, canaryHits: 0, missingKey: 0 };

createServer((req, res) => {
  if (req.method === "GET" && req.url === "/stats") {
    res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify(stats));
    return;
  }
  let body = "";
  req.on("data", (c) => (body += c));
  req.on("end", () => {
    stats.requests++;
    if (req.headers["x-api-key"] !== "e2e-fake-key") stats.missingKey++;
    const lower = body.toLowerCase();
    stats.canaryHits += canaries.filter((c) => lower.includes(c)).length;
    res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify(mockClaude(JSON.parse(body))));
  });
}).listen(port, "127.0.0.1");
