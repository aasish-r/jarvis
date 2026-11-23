package com.jarvis.wellbeing.data.finance

import com.jarvis.wellbeing.data.coaching.bellAgenda
import com.jarvis.wellbeing.data.coaching.coachingTypeLabel
import com.jarvis.wellbeing.data.conversation.PendingSuggestion
import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Money bell items on the phone (#536): label, open-only, hidden password, order. */
class FinanceSuggestionTest {
    private val today = LocalDate.parse("2026-11-19")

    @Test
    fun renewalAndReviewAreOpenedNeverApproved() {
        assertTrue(isFinanceOpenType("finance_renewal"))
        assertTrue(isFinanceOpenType("finance_review"))
        assertFalse(isFinanceOpenType("task"))
        assertFalse(isFinanceOpenType("coaching_check_back"))
        assertFalse(isFinanceOpenType("finance_statement_password"))
        assertFalse(isFinanceOpenType(null))
    }

    @Test
    fun financeTypesShowAReadableLabelNotTheWireType() {
        assertEquals("Renewal", coachingTypeLabel("finance_renewal"))
        assertEquals("Money", coachingTypeLabel("finance_review"))
        assertEquals("task", coachingTypeLabel("task"))
    }

    @Test
    fun theStatementPasswordItemNeverReachesTheAndroidBell() {
        val agenda = bellAgenda(
            listOf(
                item("p1", "finance_statement_password", "2026-11-19T09:00:00Z"),
                item("r1", "finance_renewal", "2026-11-19T08:00:00Z"),
            ),
            today,
        )
        assertEquals(listOf("r1"), agenda.map { it.id })
        assertTrue(isHiddenOnAndroid("finance_statement_password"))
        assertTrue(isHiddenOnAndroid("statement_unlock"))
        assertFalse(isHiddenOnAndroid("finance_renewal"))
    }

    @Test
    fun moneyItemsSortAfterTheRestWithRenewalFirst() {
        val agenda = bellAgenda(
            listOf(
                item("row", "finance_review", "2026-11-19T12:00:00Z", mapOf("ref_type" to "row")),
                item("acct", "finance_review", "2026-11-19T11:00:00Z", mapOf("ref_type" to "account")),
                item("ren", "finance_renewal", "2026-11-19T10:00:00Z"),
                item("task", "task", "2026-11-19T09:00:00Z"),
                item("cb", "coaching_offer", "2026-11-19T08:00:00Z"),
            ),
            today,
        )
        // Server ranks: coaching 0-2, other 3 (renewal 3), account 4, row 5.
        // Task and renewal share rank 3, newest first.
        assertEquals(listOf("cb", "ren", "task", "acct", "row"), agenda.map { it.id })
    }

    @Test
    fun aRenewalWithoutBodyTextStillReadsAsAQuestion() {
        val renewal = item(
            "r1", "finance_renewal", "2026-11-19T08:00:00Z",
            mapOf("bill_name" to "Netflix"), body = "",
        )
        assertEquals("Worth renewing Netflix?", financeBodyText(renewal))
        assertEquals("Worth renewing?", financeBodyText(renewal.copy(parsedData = emptyMap())))
        assertEquals("Server text", financeBodyText(renewal.copy(bodyText = "Server text")))
    }

    private fun item(
        id: String,
        type: String,
        createdAt: String,
        data: Map<String, Any?> = emptyMap(),
        body: String = "body",
    ) = PendingSuggestion(
        id = id,
        type = type,
        bodyText = body,
        parsedData = data,
        createdAt = createdAt,
    )
}
