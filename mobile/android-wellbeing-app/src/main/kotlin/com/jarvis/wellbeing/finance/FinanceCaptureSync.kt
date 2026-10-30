package com.jarvis.wellbeing.finance

import android.content.Context
import com.jarvis.wellbeing.PairingApi

/** The one upload entry point used by the listener, the SMS receiver and Settings. */
object FinanceCaptureSync {
    /**
     * Flush the filtered queue with the stored device token. Returns null when
     * the phone is unpaired (nothing to do, never an error the user cannot act on).
     */
    fun uploadPending(context: Context): FinanceCaptureUploader.Result? {
        val queue = FinanceCaptureStore.forContext(context)
        val prefs = PairingApi.prefs(context)
        val token = PairingApi.storedToken(prefs)
        if (token.isEmpty()) return null
        return FinanceCaptureUploader.flush(
            queue = queue,
            serverUrl = PairingApi.storedServerUrl(prefs),
            token = token,
            http = WellbeingCaptureHttpClient,
        )
    }
}
