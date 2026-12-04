package com.jarvis.wellbeing

import android.app.job.JobParameters
import android.app.job.JobService
import android.content.Context
import android.util.Log

/** Runs the 15-minute wellbeing sync, then the Health Connect import when allowed. */
class WellbeingSyncJobService : JobService() {
    override fun onStartJob(params: JobParameters): Boolean {
        Thread {
            try {
                val outcome = WellbeingSync.performSync(applicationContext, null)
                Log.i(TAG, outcome.message)
                // Keep the pause's cached focus windows fresh on the same cadence (#557).
                FocusPauseScheduler.wakeBlocking(applicationContext)
                if (HealthConnectApi.canReadInBackground(applicationContext)) {
                    val prefs = getSharedPreferences("jarvis_wellbeing", MODE_PRIVATE)
                    val health = HealthConnectApi.sync(
                        applicationContext,
                        prefs.getString("server_url", "https://jarvis-assist.help").orEmpty(),
                        prefs.getString("device_token", "").orEmpty(),
                    )
                    Log.i(TAG, health.message)
                } else {
                    // No background Health Connect read: still capture the
                    // activity half of the sleep evidence (#175) so the nightly
                    // windows exist when a foreground sync can upload them.
                    SleepEvidenceCapture.captureIfEnabled(applicationContext)
                }
            } catch (e: Exception) {
                Log.w(TAG, "Auto sync failed", e)
            } finally {
                jobFinished(params, false)
            }
        }.start()
        return true
    }

    override fun onStopJob(params: JobParameters): Boolean = false

    companion object {
        private const val TAG = "JarvisWellbeing"
    }
}
