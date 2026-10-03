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
            "Jarvis reads periods, steps, and workouts to sync your existing health record. " +
            "It does not read nutrition data."
        setContentView(view)
    }
}
