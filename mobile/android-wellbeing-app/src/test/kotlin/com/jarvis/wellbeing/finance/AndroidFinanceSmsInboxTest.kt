package com.jarvis.wellbeing.finance

import android.content.ContentProvider
import android.content.ContentValues
import android.content.Context
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri
import android.provider.Telephony
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowContentResolver

/**
 * The production inbox seam (#339): it maps `content://sms/inbox` rows through
 * the Sms projection, applies the limit itself and asks the provider for a
 * windowed, newest-first read. Robolectric routes the query to a fake telephony
 * provider, so no device/SMS database is touched.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class AndroidFinanceSmsInboxTest {
    private val now = 1_800_000_000_000L

    private class FakeSmsProvider : ContentProvider() {
        var lastSelection: String? = null
        var lastSelectionArgs: Array<String>? = null
        var lastSortOrder: String? = null
        var rows: List<Array<Any?>> = emptyList()

        override fun onCreate(): Boolean = true

        override fun query(
            uri: Uri,
            projection: Array<out String>?,
            selection: String?,
            selectionArgs: Array<out String>?,
            sortOrder: String?,
        ): Cursor {
            lastSelection = selection
            lastSelectionArgs = selectionArgs?.map { it }.orEmpty().toTypedArray()
            lastSortOrder = sortOrder
            val columns = projection ?: arrayOf(
                Telephony.Sms._ID,
                Telephony.Sms.ADDRESS,
                Telephony.Sms.BODY,
                Telephony.Sms.DATE,
            )
            val cursor = MatrixCursor(columns)
            rows.forEach { cursor.addRow(it) }
            return cursor
        }

        override fun getType(uri: Uri): String? = null

        override fun insert(uri: Uri, values: ContentValues?): Uri? = null

        override fun delete(uri: Uri, selection: String?, selectionArgs: Array<out String>?): Int = 0

        override fun update(
            uri: Uri,
            values: ContentValues?,
            selection: String?,
            selectionArgs: Array<out String>?,
        ): Int = 0
    }

    @Test
    fun `maps inbox rows and asks for a windowed newest-first read`() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val provider = FakeSmsProvider().apply {
            rows = listOf(
                arrayOf(2L, "VK-ICICIB", "Rs.200.00 debited from A/c XX5678.", now - 5 * 86_400_000L),
                arrayOf(1L, "VK-HDFCBK", "Rs.500.00 debited from A/c XX1234.", now - 10 * 86_400_000L),
            )
        }
        ShadowContentResolver.registerProviderInternal("sms", provider)
        val since = now - 365L * 86_400_000L

        val rows = AndroidFinanceSmsInbox(context).read(since, Long.MAX_VALUE, 10)

        assertEquals(2, rows.size)
        assertEquals("VK-ICICIB", rows[0].address)
        assertEquals("Rs.200.00 debited from A/c XX5678.", rows[0].body)
        assertEquals(2L, rows[0].id)
        assertTrue(rows[0].dateMs > rows[1].dateMs)
        assertEquals("${Telephony.Sms.DATE} >= ?", provider.lastSelection)
        assertEquals(listOf(since.toString()), provider.lastSelectionArgs?.toList())
        assertEquals("${Telephony.Sms.DATE} DESC", provider.lastSortOrder)
    }

    @Test
    fun `limit is enforced on-device even if the provider returns more`() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val provider = FakeSmsProvider().apply {
            rows = (1..5).map { index ->
                arrayOf(
                    index.toLong(),
                    "VK-HDFCBK",
                    "Rs.$index.00 debited from A/c XX1234.",
                    now - index * 86_400_000L,
                )
            }
        }
        ShadowContentResolver.registerProviderInternal("sms", provider)

        val rows = AndroidFinanceSmsInbox(context).read(
            now - 365L * 86_400_000L,
            Long.MAX_VALUE,
            3,
        )

        assertEquals(3, rows.size)
        assertEquals(0, AndroidFinanceSmsInbox(context).read(now, Long.MAX_VALUE, 0).size)
    }

    @Test
    fun `a resume cutoff becomes an exclusive upper bound`() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val provider = FakeSmsProvider().apply {
            rows = listOf(
                arrayOf(2L, "VK-HDFCBK", "Rs.200.00 debited from A/c XX1234.", now - 20 * 86_400_000L),
            )
        }
        ShadowContentResolver.registerProviderInternal("sms", provider)
        val since = now - 365L * 86_400_000L
        val until = now - 10 * 86_400_000L

        AndroidFinanceSmsInbox(context).read(since, until, 10)

        assertEquals("${Telephony.Sms.DATE} >= ? AND ${Telephony.Sms.DATE} < ?", provider.lastSelection)
        assertEquals(listOf(since.toString(), until.toString()), provider.lastSelectionArgs?.toList())
    }
}
