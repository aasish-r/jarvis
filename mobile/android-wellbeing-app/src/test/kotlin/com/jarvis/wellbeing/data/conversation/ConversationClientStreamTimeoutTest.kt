package com.jarvis.wellbeing.data.conversation

import java.io.InputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference
import kotlin.concurrent.thread
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.test.runTest
import okhttp3.OkHttpClient
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test

/**
 * Regression coverage for the 2026-10-25 production incident: a Conversation
 * turn aborted with "Conversation stream interrupted: timeout" because the SSE
 * read rode on OkHttp's default 10s read timeout and a healthy model turn can
 * sit quiet far longer than that.
 *
 * The test runs a real (if tiny) SSE server on a localhost [ServerSocket] and
 * hands [ConversationClient] a client whose read timeout is only 300ms. The
 * stream idles ~800ms between two frames, so the old code throws
 * SocketTimeoutException here while the stream client's 120s read timeout rides
 * it out and the turn completes.
 */
class ConversationClientStreamTimeoutTest {

    @Test
    fun idleLongerThanTheInjectedReadTimeoutStillCompletesTheTurn() = runTest {
        ServerSocket(0, 1, InetAddress.getByName("127.0.0.1")).use { server ->
            val serverFailure = AtomicReference<Throwable?>(null)
            val serverThread = thread(
                isDaemon = true,
                name = "conversation-sse-test-server",
            ) {
                try {
                    server.accept().use { socket ->
                        // Drain the POST headers and body first: closing a
                        // socket with unread inbound bytes can reset the
                        // connection and drop the frames we just wrote.
                        drainRequest(socket.getInputStream())

                        val output = socket.getOutputStream()
                        output.write(
                            (
                                "HTTP/1.1 200 OK\r\n" +
                                    "Content-Type: text/event-stream\r\n" +
                                    "Connection: close\r\n" +
                                    "\r\n" +
                                    "event: thinking\ndata: {}\n\n"
                                ).toByteArray(),
                        )
                        output.flush()

                        // The quiet stretch a thinking model causes: longer
                        // than the 300ms read timeout under test.
                        Thread.sleep(IDLE_MS)

                        output.write(
                            "event: done\ndata: {\"message_id\":\"m1\"}\n\n".toByteArray(),
                        )
                        output.flush()
                    }
                } catch (t: Throwable) {
                    serverFailure.set(t)
                }
            }

            try {
                val events = mutableListOf<ConversationEvent>()
                val client = ConversationClient(
                    baseUrl = "http://127.0.0.1:${server.localPort}",
                    deviceToken = "tok",
                    httpClient = OkHttpClient.Builder()
                        .readTimeout(300, TimeUnit.MILLISECONDS)
                        .build(),
                    ioDispatcher = Dispatchers.Unconfined,
                )

                // Old code: throws ConversationException("Conversation stream
                // interrupted: timeout") from the 300ms read timeout.
                client.streamTurn("hi") { events.add(it) }

                serverThread.join(2_000)
                assertNull(
                    "the SSE test server failed: ${serverFailure.get()}",
                    serverFailure.get(),
                )
                assertFalse("the SSE test server is still running", serverThread.isAlive)
                assertEquals(
                    listOf(ConversationEvent.Thinking, ConversationEvent.Done("m1")),
                    events,
                )
            } finally {
                server.close()
            }
        }
    }

    /** Read the request line + headers, then the body, leaving nothing unread. */
    private fun drainRequest(input: InputStream) {
        val headers = StringBuilder()
        while (true) {
            val next = input.read()
            if (next == -1) return
            headers.append(next.toChar())
            if (headers.endsWith("\r\n\r\n")) break
        }
        val contentLength = Regex("(?i)content-length:\\s*(\\d+)")
            .find(headers)
            ?.groupValues
            ?.get(1)
            ?.toInt()
            ?: 0
        repeat(contentLength) {
            if (input.read() == -1) return
        }
    }

    private companion object {
        const val IDLE_MS = 800L
    }
}
