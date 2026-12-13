package com.jarvis.wellbeing.data.conversation

import java.io.File
import java.util.Base64
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.test.runTest
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import okio.Buffer
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Coverage for the production turn adapter (#137): an attached photo travels
 * inline as base64 in the request body, a text-only turn is byte-for-byte
 * unchanged, and an unreadable photo fails the turn rather than silently
 * dropping the image.
 *
 * The client is exercised with an OkHttp interceptor that captures the outgoing
 * request and answers with a one-frame SSE stream, so the real body-building
 * path is covered without MockWebServer.
 */
class ConversationClientTurnTest {

    @Test
    fun attachedTurnSendsTheCachedJpegAsBase64() = runTest {
        val bytes = byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 1, 2, 3, 4)
        val file = File.createTempFile("jarvis-attachment", ".jpg")
        file.writeBytes(bytes)
        try {
            val capture = CapturingHttpClient()
            val client = capture.newClient()
            val attachment = PendingAttachment(
                uri = "file://${file.absolutePath}",
                contentType = "image/jpeg",
                sizeBytes = bytes.size.toLong(),
            )

            client.streamTurn("look at this", attachment) {}

            val body = JSONObject(capture.lastRequest!!.bodyText())
            assertEquals("look at this", body.getString("message"))
            val sent = body.getJSONObject("attachment")
            assertEquals("image/jpeg", sent.getString("media_type"))
            assertEquals(Base64.getEncoder().encodeToString(bytes), sent.getString("data"))
        } finally {
            file.delete()
        }
    }

    @Test
    fun journalFallbackSavesWithTheDeviceToken() = runTest {
        // #577 AC15: PUT /api/journal/{date} admits device tokens
        // (get_user_from_jwt_or_device), so Save to journal goes there directly.
        val capture = CapturingHttpClient()
        val client = capture.newClient()

        client.saveJournalEntry(java.time.LocalDate.parse("2026-12-13"), "a thought")

        val request = capture.lastRequest!!
        assertEquals("PUT", request.method)
        assertEquals("https://example.test/api/journal/2026-12-13", request.url.toString())
        assertEquals("Bearer tok", request.header("Authorization"))
        assertEquals("a thought", JSONObject(request.bodyText()).getString("text"))
    }

    @Test
    fun missingContentTypeDefaultsToJpeg() = runTest {
        val file = File.createTempFile("jarvis-attachment", ".jpg")
        file.writeBytes(byteArrayOf(7, 8, 9))
        try {
            val capture = CapturingHttpClient()
            val client = capture.newClient()

            client.streamTurn(
                "no type",
                PendingAttachment(uri = "file://${file.absolutePath}"),
            ) {}

            val sent = JSONObject(capture.lastRequest!!.bodyText()).getJSONObject("attachment")
            assertEquals("image/jpeg", sent.getString("media_type"))
        } finally {
            file.delete()
        }
    }

    @Test
    fun textOnlyTurnKeepsTheOriginalBody() = runTest {
        val capture = CapturingHttpClient()
        val client = capture.newClient()

        client.streamTurn("hello") {}

        // No attachment key, exactly the pre-#137 body shape.
        assertEquals("""{"message":"hello"}""", capture.lastRequest!!.bodyText())
    }

    @Test
    fun unreadableAttachmentFailsTheTurnInsteadOfDroppingTheImage() = runTest {
        val missing = File(
            System.getProperty("java.io.tmpdir"),
            "jarvis-missing-${System.nanoTime()}.jpg",
        )
        val capture = CapturingHttpClient()
        val client = capture.newClient()
        val attachment = PendingAttachment(uri = "file://${missing.absolutePath}")

        val error = runCatching {
            client.streamTurn("with photo", attachment) {}
        }.exceptionOrNull()

        assertTrue("expected a ConversationException, got $error", error is ConversationException)
        assertNull("no request must be sent for an unreadable attachment", capture.lastRequest)
    }

    /** Captures the outgoing request and answers with a one-frame SSE stream. */
    private class CapturingHttpClient {
        var lastRequest: Request? = null
        private val httpClient = OkHttpClient.Builder()
            .addInterceptor { chain ->
                val request = chain.request()
                lastRequest = request
                Response.Builder()
                    .request(request)
                    .protocol(Protocol.HTTP_1_1)
                    .code(200)
                    .message("OK")
                    .body(
                        "event: done\ndata: {\"message_id\":\"m1\"}\n\n"
                            .toResponseBody("text/event-stream".toMediaType()),
                    )
                    .build()
            }
            .build()

        fun newClient() = ConversationClient(
            baseUrl = "https://example.test",
            deviceToken = "tok",
            httpClient = httpClient,
            ioDispatcher = Dispatchers.Unconfined,
        )
    }

    private fun Request.bodyText(): String {
        val buffer = Buffer()
        body!!.writeTo(buffer)
        return buffer.readUtf8()
    }
}
