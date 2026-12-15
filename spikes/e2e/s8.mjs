// S8 (AC6) after s5.mjs: the per-call record shows zero detector hits after masking and zero
// unresolved placeholders, and the stored summary, decrypted here on the client, reads sensibly with
// real values restored. The summary is printed to this terminal only and never written to disk.
// Usage: SPIKE_PROPERTIES=/path/to/spike.properties node s8.mjs
import { canaries, check, client, decryptField, dropState, finish, loadProps, loadState } from "./lib.mjs";

const props = loadProps();
const { userId, dek, jobId } = loadState(props);
const api = client(props, userId);
console.log(`S8 against ${props.workerUrl} as ${userId}\n`);

const calls = (await api("GET", "/llm-calls")).body;
const rec = Array.isArray(calls) ? calls.find((c) => c.jobId === jobId) : undefined;
check("1. a per-call record exists for the job", !!rec);
check("2. zero detector hits after masking", rec?.detectorHitsAfterMask === 0, `got ${rec?.detectorHitsAfterMask}`);
check("3. zero unresolved placeholders", rec?.unresolvedPlaceholders === 0, `got ${rec?.unresolvedPlaceholders}`);
check(
  "4. record is content-free",
  !!rec && Object.keys(rec).sort().join() === "createdAt,detectorHitsAfterMask,id,jobId,latencyMs,requestBytes,unresolvedPlaceholders",
);

const dump = (await api("GET", "/debug/dump")).body;
const row = dump.summaries?.find((s) => s.jobId === jobId);
check("5. summary stored as field ciphertext", typeof row?.body === "string" && row.body.startsWith("f1.dek:tasks:1."));
let text = "";
try {
  text = await decryptField(dek, "summaries", row.id, "body", row.body);
  check("6. summary decrypts on the client with the DEK", true);
} catch {
  check("6. summary decrypts on the client with the DEK", false);
}

const leftovers = text.match(/\[\[[^\]]{1,40}\]\]/g) ?? [];
check("7. no placeholder tokens left in the summary", leftovers.length === 0, leftovers.length ? `${leftovers.length} left` : "");
const realValues = {
  "Rohan Iyer": "Rohan Iyer",
  upi: canaries.never_send.upi[0],
  card: canaries.never_send.card[0],
  pan: canaries.never_send.pan[0],
  phone: canaries.never_send.phone[1],
};
const restored = Object.entries(realValues)
  .filter(([, v]) => text.includes(v))
  .map(([k]) => k);
check("8. real values restored in the summary", restored.length > 0, `restored: ${restored.join(", ") || "none"}`);
check("9. summary is sensible text", text.length >= 40 && /goa|trip|refund|card|pay/i.test(text), `${text.length} chars`);

console.log("\n--- decrypted summary (terminal only, not saved) ---");
console.log(text);
console.log("--- end ---");

dropState(props);
finish();
