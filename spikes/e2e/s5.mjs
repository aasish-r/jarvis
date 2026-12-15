// S5 (AC5 + the AC6 request half) against the deployed jarvis-spike-vault Worker.
// Uses a fresh userId per run (not owner-spike, which belongs to the Android helper), so reruns are clean.
// Usage: SPIKE_PROPERTIES=/path/to/spike.properties node s5.mjs
import { b64uEncode, canaries, canaryHits, check, client, finish, loadProps, saveState, sleep } from "./lib.mjs";

const props = loadProps();
const userId = `e2e-${Date.now().toString(36)}`;
const api = client(props, userId);
const dek = b64uEncode(crypto.getRandomValues(new Uint8Array(32))); // throwaway DEK for this run only
const t = canaries.sample_task;
console.log(`S5 against ${props.workerUrl} as ${userId}\n`);

// 1. The canary task.
const put = await api("POST", "/tasks", { ...t, status: "open", dueAt: Date.now() - 60_000, grant: { keys: { tasks: dek } } }, "1 POST /tasks (cold)");
check("1. canary task stored", put.status === 200 && put.body.id === t.id, `status ${put.status}`);

// 2. A due nightly-summary job.
const now = Date.now();
const job = await api("POST", "/jobs", {
  kind: "nightly-summary",
  categories: ["tasks"],
  dueAt: now,
  notAfter: now + 3_600_000,
  coalesceKey: `nightly-summary:${new Date(now).toISOString().slice(0, 10)}`,
}, "2 POST /jobs");
check("2. due nightly-summary job created", job.status === 200 && typeof job.body.id === "string", `status ${job.status}`);
const jobId = job.body.id;

// 3. The alarm promotes it to ready; with no grant it stays ready.
const jobRow = async (label) => (await api("GET", "/jobs", undefined, label)).body.find?.((j) => j.id === jobId);
let row;
for (let i = 0; i < 20; i++) {
  row = await jobRow("3 GET /jobs (poll)");
  if (row?.status === "ready") break;
  await sleep(500);
}
check("3a. alarm made the job ready", row?.status === "ready", `status ${row?.status}`);
check("3b. wakeSentAt recorded (FCM send skipped or sent)", typeof row?.wakeSentAt === "number");
await sleep(5000);
row = await jobRow("3 GET /jobs (after 5 s)");
const ready = await api("GET", "/jobs/ready", undefined, "3 GET /jobs/ready");
check(
  "3c. still ready after 5 s with no grant, nothing ran",
  row?.status === "ready" && row.attempts === 0 && ready.body.some?.((j) => j.id === jobId),
  `status ${row?.status}, attempts ${row?.attempts}`,
);
const readyShape = ready.body.every?.((j) => Object.keys(j).sort().join() === "categories,dueAt,id,kind");
check("3d. /jobs/ready is content-free", readyShape);

// 4. A finance-only grant does not run it.
const fin = await api("POST", "/jobs/grant", { grantId: crypto.randomUUID(), deviceId: "e2e-node", keys: { finance: b64uEncode(crypto.getRandomValues(new Uint8Array(32))) } }, "4 POST /jobs/grant (finance)");
row = await jobRow("4 GET /jobs");
check("4. finance-only grant runs nothing; job stays ready", fin.status === 200 && Array.isArray(fin.body) && fin.body.length === 0 && row?.status === "ready", `grant -> ${JSON.stringify(fin.body)}`);

// 5. A tasks grant runs it to done with one real Claude call.
const grantId = crypto.randomUUID();
const g = await api("POST", "/jobs/grant", { grantId, deviceId: "e2e-node", keys: { tasks: dek } }, "5 POST /jobs/grant (tasks, Claude)");
check(
  "5a. tasks grant runs the job to done",
  g.status === 200 && g.body.length === 1 && g.body[0].id === jobId && g.body[0].status === "done" && g.body[0].resultCode === "ok",
  `${g.status} ${JSON.stringify(g.body)}`,
);
const calls = (await api("GET", "/llm-calls", undefined, "5 GET /llm-calls")).body;
check("5b. exactly one Claude call recorded", Array.isArray(calls) && calls.length === 1, `records: ${calls.length}`);
if (calls[0]) {
  const { detectorHitsAfterMask, unresolvedPlaceholders, requestBytes, latencyMs } = calls[0];
  console.log(`      call record: ${JSON.stringify({ detectorHitsAfterMask, unresolvedPlaceholders, requestBytes, latencyMs })}`);
}

// 6. Replaying the grant changes nothing.
const before = (await api("GET", "/debug/dump", undefined, "6 GET /debug/dump (before)")).raw;
const replay = await api("POST", "/jobs/grant", { grantId, deviceId: "e2e-node", keys: { tasks: dek } }, "6 POST /jobs/grant (replay)");
const after = (await api("GET", "/debug/dump", undefined, "6 GET /debug/dump (after)")).raw;
const calls2 = (await api("GET", "/llm-calls", undefined, "6 GET /llm-calls")).body;
check("6a. replayed grant returns the earlier results", JSON.stringify(replay.body) === JSON.stringify(g.body));
check("6b. raw dump byte-identical after replay", before === after);
check("6c. no second Claude call", calls2.length === calls.length);

// 7. The raw dump has no canary.
const hits = canaryHits(after);
check("7. GET /debug/dump contains no canary", hits.length === 0, hits.length ? `found types: ${hits.join(",")}` : "");
check("7b. dump holds no DEK", !after.includes(dek));

saveState(props, { userId, dek, jobId });
finish();
