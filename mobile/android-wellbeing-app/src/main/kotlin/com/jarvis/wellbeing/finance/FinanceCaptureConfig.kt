package com.jarvis.wellbeing.finance

import com.jarvis.wellbeing.BuildConfig

/**
 * On-device capture policy for Money (#331, ADR-0055).
 *
 * The phone is a *filter*, never an accountant: it decides only whether a
 * notification or SMS is worth uploading, and the backend re-parses the raw
 * text with the same deterministic rules the Gmail path uses. Keep the two
 * allowlists in sync with `backend/app/domains/finance/capture/parsers.py`.
 */
object FinanceCaptureConfig {
    /**
     * SMS is a personal-build-only feature: a Google Play build must omit the
     * READ_SMS permission and this flag compiles the read path out. See
     * `mobile/README.md` for the Play policy constraint.
     */
    const val SMS_CAPTURE_ENABLED: Boolean = BuildConfig.SMS_CAPTURE

    data class AllowedApp(val packageName: String, val label: String)

    /** Bank/UPI apps whose payment notifications are read. Never the whole stream. */
    val ALLOWED_APPS: List<AllowedApp> = listOf(
        AllowedApp("com.google.android.apps.nbu.paisa.user", "Google Pay"),
        AllowedApp("com.phonepe.app", "PhonePe"),
        AllowedApp("net.one97.paytm", "Paytm"),
        AllowedApp("in.org.npci.upiapp", "BHIM"),
        AllowedApp("com.snapwork.hdfc", "HDFC Bank"),
        AllowedApp("com.csam.icici.bank.imobile", "ICICI Bank"),
        AllowedApp("com.sbi.lotusintouch", "SBI YONO"),
        AllowedApp("com.axis.mobile", "Axis Bank"),
        AllowedApp("com.kotak.mahindra.bank", "Kotak Bank"),
    )

    val ALLOWED_PACKAGES: Set<String> = ALLOWED_APPS.map { it.packageName }.toSet()

    /** DLT transactional sender ids; the operator prefix (VK-/AD-/…) is stripped. */
    val BANK_SMS_SENDERS: Set<String> = setOf(
        "HDFCBK",
        "HDFCBN",
        "ICICIB",
        "ICICIBN",
        "SBIINB",
        "SBICRD",
        "SBISMS",
        "AXISBK",
        "KOTAKB",
    )

    /** Best-effort retention: the queue holds filtered texts only, never history. */
    const val MAX_QUEUE_ITEMS = 200
    const val MAX_BATCH_ITEMS = 20
    const val MAX_BODY_CHARS = 1000
    const val MAX_TITLE_CHARS = 160

    const val INGEST_PATH = "/api/finance/device/ingest"

    const val PREF_SMS_OPT_IN = "finance_sms_opt_in"
    const val PREF_QUEUE = "finance_capture_queue"
    const val PREF_LAST_UPLOAD_MS = "finance_capture_last_upload_ms"
    const val PREF_LAST_UPLOAD_COUNT = "finance_capture_last_upload_count"
    const val PREF_LAST_ERROR = "finance_capture_last_error"
}
