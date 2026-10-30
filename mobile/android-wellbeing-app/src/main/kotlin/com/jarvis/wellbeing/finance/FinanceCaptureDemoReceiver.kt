package com.jarvis.wellbeing.finance

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.jarvis.wellbeing.BuildConfig

/**
 * Debug-only demo injector for #331's acceptance flow.
 *
 * Declared in `src/debug/AndroidManifest.xml` so a release build never exposes
 * it, and gated on [BuildConfig.DEBUG] as a second lock. It pushes a synthetic
 * allowlisted transaction through the *same* filter → queue → upload path a real
 * bank notification takes, so the owner can see a phone capture land in the
 * Money review strip without waiting for a real payment:
 *
 * `adb shell am broadcast -a com.jarvis.wellbeing.DEBUG_CAPTURE \
 *   --es package com.google.android.apps.nbu.paisa.user \
 *   --es title "Payment successful" \
 *   --es text "You paid ₹250.00 to Swiggy"`
 *
 * The backend still re-parses the text, so the injected item is evidence, not a
 * trusted write. See mobile/README.md "Demo a phone capture".
 */
class FinanceCaptureDemoReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (!BuildConfig.DEBUG) return
        val target = intent.getStringExtra("package") ?: return
        val title = intent.getStringExtra("title")
        val text = intent.getStringExtra("text") ?: return
        val postedAtMs = intent.getLongExtra("posted_at_ms", System.currentTimeMillis())

        val candidate = FinanceTransactionFilter.classify(
            source = "phone",
            sender = target,
            title = title,
            body = text,
            postedAtMs = postedAtMs,
        ) ?: return

        FinanceCaptureStore.forContext(context).enqueue(candidate)
        Thread { FinanceCaptureSync.uploadPending(context.applicationContext) }.start()
    }
}
