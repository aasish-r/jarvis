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

    /**
     * DLT sender headers (the stable six-char part of `AD-HDFCBK-S`); the
     * operator prefix and type suffix are stripped before matching. Keep in sync
     * with `_BANK_SMS_SENDERS` in `capture/parsers.py`: the phone filters, the
     * server is the authority.
     */
    val BANK_SMS_SENDERS: Set<String> = setOf(
        "HDFCBK",
        "HDFCBN",
        "ICICIB",
        "ICICIBN",
        "ICICIT",
        "SBIINB",
        "SBICRD",
        "SBISMS",
        "AXISBK",
        "KOTAKB",
        "UTKSPR",
        "UTKBNK",
        "DOPBNK",
        "IPBMSG",
        "UCOBNK",
    )

    /** Best-effort retention: the queue holds filtered texts only, never history. */
    const val MAX_QUEUE_ITEMS = 200
    const val MAX_BATCH_ITEMS = 20
    const val MAX_BODY_CHARS = 1000
    const val MAX_TITLE_CHARS = 160

    const val INGEST_PATH = "/api/finance/device/ingest"

    // One-time past-SMS import (#339): bounded so an inbox walk cannot pin the
    // device or import a whole year of history in a single run.
    const val BACKFILL_WINDOW_DAYS = 365
    const val BACKFILL_MAX_SCAN = 1_500
    const val BACKFILL_MAX_IMPORT = 200
    const val BACKFILL_FLUSH_EVERY = 40

    const val PREF_SMS_OPT_IN = "finance_sms_opt_in"
    const val PREF_QUEUE = "finance_capture_queue"
    const val PREF_LAST_UPLOAD_MS = "finance_capture_last_upload_ms"
    const val PREF_LAST_UPLOAD_COUNT = "finance_capture_last_upload_count"
    const val PREF_LAST_ERROR = "finance_capture_last_error"
    // The suffix versions the one-time import cursor against the sender-parsing
    // rules. Bump it whenever the allowlist or DLT normalisation changes so a
    // run that skipped rows under the older rules re-scans them (re-scans are
    // safe: the queue dedupes and server ingest is idempotent). v2 followed the
    // DLT sender-id fix that made the first import match nothing (#344).
    const val PREF_BACKFILL_LAST_AT = "finance_sms_backfill_last_at_v2"
    const val PREF_BACKFILL_CUTOFF_MS = "finance_sms_backfill_cutoff_ms_v2"
}
