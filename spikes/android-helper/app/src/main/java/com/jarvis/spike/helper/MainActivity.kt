package com.jarvis.spike.helper

import android.app.Activity
import android.os.Bundle
import android.view.ViewGroup
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.concurrent.thread

class MainActivity : Activity() {
    private lateinit var status: TextView
    private lateinit var list: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Optional config override: adb shell am start -n .../.MainActivity --es workerUrl ... --es spikeToken ... --es userId ...
        val cfg = getSharedPreferences("config", MODE_PRIVATE).edit()
        listOf("workerUrl", "spikeToken", "userId").forEach { k -> intent.getStringExtra(k)?.let { cfg.putString(k, it) } }
        cfg.apply()

        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(32, 64, 32, 32) }
        status = TextView(this)
        val btn = Button(this).apply { text = "Send test wake"; setOnClickListener { sendTestWake() } }
        val refresh = Button(this).apply { text = "Refresh"; setOnClickListener { render() } }
        list = TextView(this).apply { typeface = android.graphics.Typeface.MONOSPACE; textSize = 11f }
        root.addView(status); root.addView(btn); root.addView(refresh)
        root.addView(ScrollView(this).apply { addView(list) }, ViewGroup.LayoutParams(-1, -1))
        setContentView(root)

        thread {
            runCatching { KeyVault(applicationContext, Env.userId(applicationContext)).ensureTasksDek() }
            Scheduler.register(applicationContext)
            Scheduler.schedulePeriodic(applicationContext)
            runOnUiThread { render() }
        }
    }

    override fun onResume() { super.onResume(); render() }

    private fun render() {
        val v = KeyVault(applicationContext, Env.userId(applicationContext))
        status.text = "key: ${v.backend()} (${v.securityLevel()})\ndevice: ${Env.DEVICE_ID}\nworker: ${Env.api(this).let { if (BuildConfig.WORKER_URL.isEmpty()) "unset" else "set" }}"
        val fmt = SimpleDateFormat("MM-dd HH:mm:ss", Locale.US)
        list.text = PrefsWakeLog(this).all().joinToString("\n") {
            "${fmt.format(Date(it.at))} ${it.source.padEnd(8)} ${(it.pushToGrantMs?.toString() ?: "-").padStart(6)}ms ${it.idle}/${it.net} ${it.status}"
        }.ifEmpty { "no wake records yet" }
    }

    private fun sendTestWake() {
        thread {
            val msg = try {
                val now = System.currentTimeMillis()
                Env.api(applicationContext).createTestJob(now, "spike-test-$now"); "test job created"
            } catch (e: Exception) { "test wake failed: ${e.javaClass.simpleName}" }
            runOnUiThread { status.append("\n$msg") }
        }
    }
}
