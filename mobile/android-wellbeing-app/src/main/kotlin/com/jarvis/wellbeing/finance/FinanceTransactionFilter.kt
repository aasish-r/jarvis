package com.jarvis.wellbeing.finance

/**
 * A transaction-looking capture the phone is allowed to upload.
 *
 * [externalId] is derived deterministically from the content when it enters the
 * upload queue, so a retry of the same item is idempotent on the backend.
 */
data class FinanceCaptureCandidate(
    val source: String,
    val sender: String,
    val title: String?,
    val body: String,
    val postedAtMs: Long,
    /**
     * One-time history import (#339) provenance. Imported items use the same
     * trusted-complete auto-book gate as live capture and only stage for review
     * when confidence is lower. Live capture leaves this false.
     */
    val stageOnly: Boolean = false,
)

/**
 * The on-device filter: allowlisted app/sender + amount + a payment verb, minus
 * obvious noise (OTP, failed, payment request).
 *
 * Deliberately permissive about classification: the backend decides kind,
 * merchant and whether to book or stage. The phone only keeps the whole
 * notification stream from leaving the device.
 */
object FinanceTransactionFilter {
    private val AMOUNT_REGEX =
        Regex("""(?:Rs\.?|INR|₹)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)""", RegexOption.IGNORE_CASE)
    private val OTP_REGEX =
        Regex("""\b(?:otp|one[-\s]?time\s+password|verification\s+code)\b""", RegexOption.IGNORE_CASE)
    private val FAILED_REGEX = Regex(
        """\b(?:declined|failed|unsuccessful|not\s+processed|insufficient\s+(?:funds|limit))\b""",
        RegexOption.IGNORE_CASE,
    )
    private val REQUEST_REGEX = Regex(
        """\b(?:payment\s+request|collect\s+request|has\s+requested|requested\s+(?:rs|inr|₹))\b""",
        RegexOption.IGNORE_CASE,
    )
    private val TRANSACTION_HINT_REGEX = Regex(
        """\b(?:spent|debited|paid|paid\s+to|sent|transferred|withdrawn|credited|received|payment|purchase|(?:debit|credit)\s+with\s+amount)\b""",
        RegexOption.IGNORE_CASE,
    )

    /**
     * A DLT sender id is `<two-letter operator>-<six-char header>-<type>`
     * (`AD-HDFCBK-S`), where the operator code changes by circle and the type
     * letter is T/S/P/G. Only the six-char header is stable, so normalise to it;
     * anything that is not a DLT id (a phone number, a short code) is returned
     * untouched and fails the allowlist.
     */
    private val DLT_SENDER_REGEX = Regex("""^(?:[A-Z]{2}-)?([A-Z0-9]{6})(?:-([A-Z]))?$""")

    /**
     * Reduce an SMS sender id to its six-char DLT header for the bank allowlist.
     * Promotional (-P) and non-DLT ids are returned unchanged, so they never
     * match: a promotional sender is not a transaction alert.
     */
    fun normalizeSmsSender(sender: String): String {
        val compact = sender.trim().replace(" ", "").uppercase()
        val match = DLT_SENDER_REGEX.matchEntire(compact) ?: return compact
        if (match.groupValues[2] == "P") return compact
        return match.groupValues[1]
    }

    /** Whether this app package / SMS sender is on the allowlist for [source]. */
    fun isAllowedSender(source: String, sender: String): Boolean = when (source) {
        "phone" -> sender in FinanceCaptureConfig.ALLOWED_PACKAGES
        "sms" -> normalizeSmsSender(sender) in FinanceCaptureConfig.BANK_SMS_SENDERS
        else -> false
    }

    /** Parse the first rupee amount in [text] to paise, or null when absent. */
    fun amountMinor(text: String): Long? {
        val match = AMOUNT_REGEX.find(text) ?: return null
        val amount = match.groupValues[1].replace(",", "").toBigDecimalOrNull() ?: return null
        return amount.movePointRight(2).toLong().takeIf { it > 0 }
    }

    /**
     * Null means "do not upload": unlisted sender, no amount, or a known
     * non-transaction message. The returned body is truncated before it can
     * reach the queue/network.
     */
    fun classify(
        source: String,
        sender: String,
        title: String?,
        body: String,
        postedAtMs: Long,
    ): FinanceCaptureCandidate? {
        if (!isAllowedSender(source, sender)) return null
        val trimmedBody = body.trim()
        if (trimmedBody.isEmpty()) return null
        val trimmedTitle = title?.trim()?.takeIf { it.isNotEmpty() }
        val text = if (trimmedTitle == null) trimmedBody else "$trimmedTitle\n$trimmedBody"

        if (OTP_REGEX.containsMatchIn(text)) return null
        if (FAILED_REGEX.containsMatchIn(text)) return null
        if (REQUEST_REGEX.containsMatchIn(text)) return null
        if (amountMinor(text) == null) return null
        if (!TRANSACTION_HINT_REGEX.containsMatchIn(text)) return null

        return FinanceCaptureCandidate(
            source = source,
            sender = sender,
            title = trimmedTitle?.take(FinanceCaptureConfig.MAX_TITLE_CHARS),
            body = trimmedBody.take(FinanceCaptureConfig.MAX_BODY_CHARS),
            postedAtMs = postedAtMs,
        )
    }
}
