package com.jarvis.spike.helper

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.PowerManager

object Env {
    const val DEVICE_ID = "pixel7-1"

    /** Build-time config, overridable by prefs (set via MainActivity intent extras). */
    fun api(ctx: Context): SpikeApi {
        val p = ctx.getSharedPreferences("config", Context.MODE_PRIVATE)
        return SpikeApi(
            p.getString("workerUrl", null) ?: BuildConfig.WORKER_URL,
            p.getString("spikeToken", null) ?: BuildConfig.SPIKE_TOKEN,
            p.getString("userId", null) ?: BuildConfig.USER_ID,
        )
    }

    fun userId(ctx: Context): String =
        ctx.getSharedPreferences("config", Context.MODE_PRIVATE).getString("userId", null) ?: BuildConfig.USER_ID

    fun idleState(ctx: Context): String {
        val pm = ctx.getSystemService(PowerManager::class.java)
        return when {
            pm.isDeviceIdleMode -> "doze"
            !pm.isInteractive -> "idle"
            else -> "active"
        }
    }

    fun networkType(ctx: Context): String {
        val cm = ctx.getSystemService(ConnectivityManager::class.java)
        val caps = cm.getNetworkCapabilities(cm.activeNetwork) ?: return "none"
        return when {
            caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> "wifi"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> "cell"
            else -> "none"
        }
    }
}
