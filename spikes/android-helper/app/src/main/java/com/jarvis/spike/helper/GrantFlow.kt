package com.jarvis.spike.helper

import java.util.UUID

/** Where the unwrapped DEKs come from. The helper holds no `finance` key. */
interface DekSource {
    fun categories(): Set<String>
    /** b64u DEK, unwrapped on demand. Never log the return value. */
    fun dek(category: String): String
}

interface StateStore {
    fun get(key: String): String?
    fun put(key: String, value: String?)
}

data class WakeRecord(
    val at: Long, val source: String, val status: String,
    val pushToGrantMs: Long?, val idle: String, val net: String, val jobs: Int,
)

interface WakeLog { fun add(r: WakeRecord) }

data class FlowOutcome(val record: WakeRecord, val granted: List<GrantResult>)

class GrantFlow(
    private val api: SpikeApi,
    private val deks: DekSource,
    private val state: StateStore,
    private val log: WakeLog,
    private val deviceId: String,
    private val now: () -> Long = System::currentTimeMillis,
    private val idle: () -> String = { "active" },
    private val net: () -> String = { "wifi" },
) {
    /** Poll, filter by category, grant once, report. Throws on transport errors so WorkManager retries. */
    fun run(source: String, pushReceivedAt: Long): FlowOutcome {
        val pollAt = now()
        val have = deks.categories()
        val ready = api.readyJobs()
        // Category filter: only jobs whose categories are all held here; unwrap only what they need.
        val eligible = ready.filter { have.containsAll(it.categories) }.sortedBy { it.dueAt }
        val idleState = idle()
        val netType = net()
        if (eligible.isEmpty()) {
            val status = if (ready.isEmpty()) "no-jobs" else "no-eligible"
            val rec = WakeRecord(pollAt, source, status, null, idleState, netType, 0)
            log.add(rec)
            return FlowOutcome(rec, emptyList())
        }
        val needed = eligible.flatMap { it.categories }.toSortedSet()
        // Same job set => same grantId, so a retry after a lost response is idempotent server-side.
        val setKey = eligible.map { it.id }.sorted().joinToString(",")
        val prior = state.get("pendingGrant")?.split("|", limit = 2)
        val grantId = if (prior != null && prior.size == 2 && prior[0] == setKey) prior[1] else UUID.randomUUID().toString()
        state.put("pendingGrant", "$setKey|$grantId")
        val keys = needed.associateWith { deks.dek(it) }
        val grantSentAt = now()
        val results = api.grant(grantId, deviceId, keys)
        state.put("pendingGrant", null)
        val ok = results.all { it.status == "done" }
        val status = if (ok) "done" else results.joinToString(",") { it.status + (it.resultCode?.let { c -> ":$c" } ?: "") }
        val rec = WakeRecord(grantSentAt, source, status, grantSentAt - pushReceivedAt, idleState, netType, results.size)
        log.add(rec)
        // Stats are best-effort: a failure here must not re-run the grant.
        runCatching { api.wakeStats(deviceId, eligible.first().id, pushReceivedAt, grantSentAt, idleState, netType, source) }
        return FlowOutcome(rec, results)
    }
}
