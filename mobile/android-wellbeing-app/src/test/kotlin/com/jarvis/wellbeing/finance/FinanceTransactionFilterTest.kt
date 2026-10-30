package com.jarvis.wellbeing.finance

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The on-device filter against the shared contract fixture (#331). The backend
 * test reads the same JSON file, so an allowlist or amount drift between phone
 * and server fails one of the two suites instead of shipping.
 */
class FinanceTransactionFilterTest {
    private fun contractCases(): Pair<JSONObject, List<JSONObject>> {
        val text = javaClass.classLoader
            .getResource("finance_device_capture_contract.json")
            .readText(Charsets.UTF_8)
        val contract = JSONObject(text)
        val array = contract.getJSONArray("cases")
        val cases = (0 until array.length()).map { array.getJSONObject(it) }
        return contract to cases
    }

    @Test
    fun `client contract expectations match the on-device filter`() {
        val (contract, cases) = contractCases()
        assertEquals(1, contract.getInt("version"))
        assertTrue(cases.size >= 10)
        for (case in cases) {
            val name = case.getString("name")
            val source = case.getString("source")
            val title = if (case.isNull("title")) null else case.getString("title")
            val body = case.getString("body")
            val expected = case.getJSONObject("expect").getJSONObject("client")
            val draft = FinanceTransactionFilter.classify(
                source = source,
                sender = case.getString("sender"),
                title = title,
                body = body,
                postedAtMs = case.getLong("posted_at_ms"),
            )
            assertEquals("$name eligible", expected.getBoolean("eligible"), draft != null)
            if (expected.getBoolean("eligible")) {
                assertNotNull("$name draft", draft)
                assertEquals(
                    "$name amount",
                    expected.getLong("amount_minor"),
                    FinanceTransactionFilter.amountMinor(
                        listOfNotNull(title, body).joinToString("\n"),
                    ),
                )
            }
            assertEquals(
                "$name posted time",
                case.getLong("posted_at_ms"),
                draft?.postedAtMs ?: case.getLong("posted_at_ms"),
            )
        }
    }

    @Test
    fun `unallowlisted apps and sms senders are dropped`() {
        assertFalse(FinanceTransactionFilter.isAllowedSender("phone", "com.whatsapp"))
        assertFalse(FinanceTransactionFilter.isAllowedSender("sms", "AD-AMAZON"))
        assertTrue(
            FinanceTransactionFilter.isAllowedSender(
                "phone", "com.google.android.apps.nbu.paisa.user",
            ),
        )
        assertTrue(FinanceTransactionFilter.isAllowedSender("sms", "VK-HDFCBK"))
        assertTrue(FinanceTransactionFilter.isAllowedSender("sms", "hdfcbk"))
        assertFalse(FinanceTransactionFilter.isAllowedSender("email", "com.snapwork.hdfc"))
    }

    @Test
    fun `sms sender ids are normalised past the operator prefix`() {
        assertEquals("HDFCBK", FinanceTransactionFilter.normalizeSmsSender("VK-HDFCBK"))
        assertEquals("ICICIB", FinanceTransactionFilter.normalizeSmsSender("vm-icicib"))
        assertEquals("SBIINB", FinanceTransactionFilter.normalizeSmsSender(" SBIINB "))
    }

    @Test
    fun `otp failed and request text is never uploaded even from an allowed app`() {
        val sender = "com.snapwork.hdfc"
        assertNull(
            FinanceTransactionFilter.classify(
                "phone", sender, "OTP", "OTP for your card is 123456. Rs.500.00", 1L,
            ),
        )
        assertNull(
            FinanceTransactionFilter.classify(
                "phone", sender, "Failed", "Payment of Rs.500.00 failed.", 1L,
            ),
        )
        assertNull(
            FinanceTransactionFilter.classify(
                "phone", sender, "Request", "Rahul has requested Rs.500.00.", 1L,
            ),
        )
    }

    @Test
    fun `text without an amount or payment verb is dropped`() {
        assertNull(
            FinanceTransactionFilter.classify(
                "phone", "net.one97.paytm", "Offer", "Win cashback on your next recharge!", 1L,
            ),
        )
        assertNull(
            FinanceTransactionFilter.classify(
                "phone", "com.snapwork.hdfc", "Notice", "Your statement is ready.", 1L,
            ),
        )
    }

    @Test
    fun `long bodies are truncated before reaching the queue`() {
        val body = "You paid ₹100.00 to Swiggy. " + "x".repeat(3000)
        val draft = FinanceTransactionFilter.classify(
            "phone", "com.phonepe.app", "Payment successful", body, 1L,
        )
        assertNotNull(draft)
        assertTrue(draft!!.body.length <= FinanceCaptureConfig.MAX_BODY_CHARS)
    }
}
