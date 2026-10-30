package com.jarvis.wellbeing.finance

import android.Manifest
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.provider.Telephony
import android.telephony.SmsMessage
import androidx.core.content.ContextCompat

/**
 * Opt-in bank-SMS capture (#331) — **personal Firebase App Distribution build only**.
 *
 * Google Play's SMS & Call Log policy only permits the SMS permission group for
 * the default SMS/Assistant handler or an approved "SMS-based money management"
 * exception (see `mobile/README.md`). A Play build must therefore omit the
 * READ_SMS/RECEIVE_SMS manifest entries and build with `-Pjarvis.smsCapture=false`,
 * which makes [FinanceCaptureConfig.SMS_CAPTURE_ENABLED] false and compiles this
 * receiver's work out.
 *
 * Even with the permission granted, capture only happens after the owner turns
 * the opt-in on in Settings; multipart SMS are joined and filtered by bank
 * sender id on the device, so no other SMS ever leaves the phone.
 */
class FinanceSmsReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (!FinanceCaptureConfig.SMS_CAPTURE_ENABLED) return
        if (intent.action != Telephony.Sms.Intents.SMS_RECEIVED_ACTION) return

        val store = FinanceCaptureStore.forContext(context)
        if (!store.smsOptIn()) return
        val granted = ContextCompat.checkSelfPermission(context, Manifest.permission.READ_SMS) ==
            PackageManager.PERMISSION_GRANTED
        if (!granted) return

        val messages: Array<SmsMessage> = Telephony.Sms.Intents.getMessagesFromIntent(intent)
            ?: return
        val grouped = messages.groupBy { (it.originatingAddress.orEmpty() to it.timestampMillis) }
        var queued = false
        for ((key, parts) in grouped) {
            val sender = key.first
            val candidate = FinanceTransactionFilter.classify(
                source = "sms",
                sender = sender,
                title = null,
                body = parts.joinToString("") { it.messageBody.orEmpty() },
                postedAtMs = key.second,
            ) ?: continue
            if (store.enqueue(candidate)) queued = true
        }
        if (queued) {
            Thread { FinanceCaptureSync.uploadPending(context.applicationContext) }.start()
        }
    }
}
