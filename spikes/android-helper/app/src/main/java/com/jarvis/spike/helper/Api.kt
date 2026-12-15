package com.jarvis.spike.helper

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException

class ApiException(val status: Int, val code: String) : IOException("http $status $code")

data class ReadyJob(val id: String, val kind: String, val categories: Set<String>, val dueAt: Long)
data class GrantResult(val id: String, val status: String, val resultCode: String?)

/** Spike Worker client (spikes/contracts/api.md). Keys travel only in JSON bodies and are never logged. */
class SpikeApi(
    baseUrl: String,
    private val token: String,
    userId: String,
    private val client: OkHttpClient = OkHttpClient(),
) {
    private val base = baseUrl.trimEnd('/') + "/v1/spike/u/" + userId
    private val json = "application/json".toMediaType()

    private fun call(method: String, path: String, body: JSONObject?): String {
        val b = Request.Builder().url(base + path).header("Authorization", "Bearer $token")
        if (method == "GET") b.get() else b.post((body ?: JSONObject()).toString().toRequestBody(json))
        client.newCall(b.build()).execute().use { r ->
            val text = r.body?.string().orEmpty()
            if (!r.isSuccessful) {
                val code = runCatching { JSONObject(text).optString("error", "unknown") }.getOrDefault("unknown")
                throw ApiException(r.code, code)
            }
            return text
        }
    }

    fun registerDevice(deviceId: String, fcmToken: String?) {
        val b = JSONObject().put("deviceId", deviceId).put("platform", "android").put("role", "helper")
        if (fcmToken != null) b.put("fcmToken", fcmToken)
        call("POST", "/devices", b)
    }

    fun readyJobs(): List<ReadyJob> {
        val arr = JSONArray(call("GET", "/jobs/ready", null))
        return (0 until arr.length()).map {
            val o = arr.getJSONObject(it)
            val cats = o.getJSONArray("categories")
            ReadyJob(o.getString("id"), o.optString("kind"), (0 until cats.length()).map { i -> cats.getString(i) }.toSet(), o.optLong("dueAt"))
        }
    }

    fun grant(grantId: String, deviceId: String, keys: Map<String, String>): List<GrantResult> {
        val k = JSONObject()
        keys.forEach { (c, v) -> k.put(c, v) }
        val arr = JSONArray(call("POST", "/jobs/grant", JSONObject().put("grantId", grantId).put("deviceId", deviceId).put("keys", k)))
        return (0 until arr.length()).map {
            val o = arr.getJSONObject(it)
            GrantResult(o.getString("id"), o.getString("status"), o.optString("resultCode").ifEmpty { null })
        }
    }

    fun wakeStats(
        deviceId: String, jobId: String?, pushReceivedAt: Long, grantSentAt: Long,
        idleState: String, networkType: String, source: String,
    ) {
        val b = JSONObject().put("deviceId", deviceId).put("pushReceivedAt", pushReceivedAt)
            .put("grantSentAt", grantSentAt).put("deviceIdleState", idleState)
            .put("networkType", networkType).put("source", source)
        if (jobId != null) b.put("jobId", jobId)
        call("POST", "/wake-stats", b)
    }

    fun createTestJob(now: Long, coalesceKey: String): String {
        val b = JSONObject().put("kind", "nightly-summary").put("categories", JSONArray().put("tasks"))
            .put("dueAt", now).put("notAfter", now + 3_600_000L).put("coalesceKey", coalesceKey)
        return JSONObject(call("POST", "/jobs", b)).optString("id")
    }
}
