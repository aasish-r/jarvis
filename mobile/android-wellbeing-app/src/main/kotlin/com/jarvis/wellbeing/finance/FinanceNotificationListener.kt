package com.jarvis.wellbeing.finance

import android.app.Notification
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification

/**
 * Reads only allowlisted bank/UPI payment notifications (#331, ADR-0055).
 *
 * Constraints that are product-visible, not bugs:
 *  - No backfill: notifications posted before the grant are never seen.
 *  - The system binds/rebinds an enabled listener, but a force-stopped app runs
 *    nothing until it is launched again, and OEM battery managers can kill the
 *    listener; capture is best-effort with gaps.
 *  - Android 15 redacts OTP content from untrusted listeners, which is fine here
 *    because OTPs are filtered out anyway.
 *
 * Filtering happens here, on the device: non-allowlisted packages are ignored
 * and their notifications are never persisted or uploaded.
 */
class FinanceNotificationListener : NotificationListenerService() {
    override fun onNotificationPosted(sbn: StatusBarNotification?) {
        if (sbn == null) return
        val store = FinanceCaptureStore.forContext(applicationContext)
        if (capture(sbn, store)) {
            Thread { FinanceCaptureSync.uploadPending(applicationContext) }.start()
        }
    }

    /** Visible for the Robolectric test; returns whether a capture was queued. */
    internal fun capture(sbn: StatusBarNotification, store: FinanceCaptureStore): Boolean {
        val packageName = sbn.packageName ?: return false
        if (!FinanceTransactionFilter.isAllowedSender("phone", packageName)) return false
        val notification: Notification = sbn.notification ?: return false
        val extras = notification.extras

        val title = extras.getCharSequence(Notification.EXTRA_TITLE)?.toString()
        val text = extras.getCharSequence(Notification.EXTRA_BIG_TEXT)?.toString()
            ?: extras.getCharSequence(Notification.EXTRA_TEXT)?.toString()
        if (text.isNullOrBlank()) return false

        val candidate = FinanceTransactionFilter.classify(
            source = "phone",
            sender = packageName,
            title = title,
            body = text,
            postedAtMs = sbn.postTime,
        ) ?: return false
        return store.enqueue(candidate)
    }
}
