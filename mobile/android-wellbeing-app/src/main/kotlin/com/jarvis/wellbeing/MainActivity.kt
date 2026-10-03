package com.jarvis.wellbeing

import android.content.Context
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import com.jarvis.wellbeing.ui.JarvisApp
import com.jarvis.wellbeing.ui.theme.JarvisTheme

/**
 * The app's single launcher entry point. Hosts the Compose 3-tab shell.
 *
 * Pairing, usage-access and Health Connect UI arrive in #126/#128/#129; the
 * background sync engine lives in [WellbeingSync] and is preserved across the
 * Java -> Kotlin transition (#135).
 */
class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()

        val prefs = getSharedPreferences(WellbeingSync.PREFS_NAME, Context.MODE_PRIVATE)
        WellbeingSync.scheduleAutoSyncIfReady(this, prefs)

        setContent {
            JarvisTheme {
                JarvisApp()
            }
        }
    }
}
