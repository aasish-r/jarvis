package com.jarvis.wellbeing.data.finance

import com.jarvis.wellbeing.data.conversation.PendingSuggestion

/** Money bell types (#536). The wire strings stay the source of truth. */
const val FINANCE_RENEWAL = "finance_renewal"
const val FINANCE_REVIEW = "finance_review"

/**
 * A card-statement password prompt. It is answered in Money settings on the web;
 * the phone has no such screen and a password must never travel through chat, so
 * Android never lists it (see [isHiddenOnAndroid]).
 */
const val FINANCE_STATEMENT_PASSWORD = "finance_statement_password" // pragma: allowlist secret

/**
 * Money items are opened, never approved: the phone asks the server to open the
 * suggestion in the Conversation, exactly like the web bell.
 */
fun isFinanceOpenType(type: String?): Boolean = type == FINANCE_RENEWAL || type == FINANCE_REVIEW

/** Bell types the Android client does not show. */
/**
 * A statement unlock question (#543): answered in the web bell with a masked field.
 * The phone has no such field and a private fact must never travel through chat.
 */
const val STATEMENT_UNLOCK = "statement_unlock"

fun isHiddenOnAndroid(type: String?): Boolean =
    type == FINANCE_STATEMENT_PASSWORD || type == STATEMENT_UNLOCK

/** The card's eyebrow for a Money type, or null for any other type. */
fun financeTypeLabel(type: String): String? = when (type) {
    FINANCE_RENEWAL -> "Renewal"
    FINANCE_REVIEW -> "Money"
    else -> null
}

/**
 * Server bell rank of a Money item, mirroring `suggestions.coaching.
 * suggestion_bell_rank`: renewals 3, then account questions 4, row questions 5.
 */
fun financeBellRank(suggestion: PendingSuggestion): Int? = when (suggestion.type) {
    FINANCE_RENEWAL -> 3
    FINANCE_REVIEW -> if (suggestion.parsedData["ref_type"] == "account") 4 else 5
    else -> null
}

/** The card's text; the server's own wording wins, with a readable fallback. */
fun financeBodyText(suggestion: PendingSuggestion): String {
    if (suggestion.bodyText.isNotBlank()) return suggestion.bodyText
    val bill = (suggestion.parsedData["bill_name"] as? String)?.takeIf { it.isNotBlank() }
    return when (suggestion.type) {
        FINANCE_RENEWAL -> if (bill != null) "Worth renewing $bill?" else "Worth renewing?"
        FINANCE_REVIEW -> "A Money question is waiting"
        else -> suggestion.bodyText
    }
}
