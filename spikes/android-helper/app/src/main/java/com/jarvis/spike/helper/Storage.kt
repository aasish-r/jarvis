package com.jarvis.spike.helper

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject

class PrefsState(ctx: Context) : StateStore {
    private val p = ctx.getSharedPreferences("state", Context.MODE_PRIVATE)
    override fun get(key: String) = p.getString(key, null)
    override fun put(key: String, value: String?) { p.edit().apply { if (value == null) remove(key) else putString(key, value) }.apply() }
}

/** Last 20 wake records, newest first. Timings and status only. */
class PrefsWakeLog(ctx: Context) : WakeLog {
    private val p = ctx.getSharedPreferences("wakelog", Context.MODE_PRIVATE)

    @Synchronized
    override fun add(r: WakeRecord) {
        val cur = all().toMutableList()
        cur.add(0, r)
        val arr = JSONArray()
        cur.take(20).forEach {
            arr.put(JSONObject().put("at", it.at).put("source", it.source).put("status", it.status)
                .put("lat", it.pushToGrantMs ?: JSONObject.NULL).put("idle", it.idle).put("net", it.net).put("jobs", it.jobs))
        }
        p.edit().putString("records", arr.toString()).apply()
    }

    fun all(): List<WakeRecord> {
        val arr = JSONArray(p.getString("records", "[]"))
        return (0 until arr.length()).map {
            val o = arr.getJSONObject(it)
            WakeRecord(o.getLong("at"), o.getString("source"), o.getString("status"),
                if (o.isNull("lat")) null else o.getLong("lat"), o.getString("idle"), o.getString("net"), o.getInt("jobs"))
        }
    }
}
