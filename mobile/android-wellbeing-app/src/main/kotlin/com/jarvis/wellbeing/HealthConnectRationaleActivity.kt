package com.jarvis.wellbeing

import android.app.Activity
import android.os.Bundle
import android.widget.TextView

/**
 * Shown by Android's Health Connect permission settings when it asks why access
 * is needed. Ported verbatim from the Java version; the manifest intent-filter
 * and alias must be preserved exactly.
 */
class HealthConnectRationaleActivity : Activity() {
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val view = TextView(this)
        view.setPadding(48, 48, 48, 48)
        view.text =
            "Jarvis reads periods, steps, workouts, active calories and sleep sessions to " +
            "sync your existing health record and to work out when you slept from this " +
            "phone and any paired watch. It does not read nutrition data."
        setContentView(view)
    }
}
