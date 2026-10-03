package com.jarvis.wellbeing.data.cache

import android.content.Context
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import com.jarvis.wellbeing.TodaySchedule
import com.jarvis.wellbeing.data.conversation.ChatMessage
import com.jarvis.wellbeing.data.conversation.ConversationAction
import java.time.LocalDate
import java.time.OffsetDateTime
import kotlinx.coroutines.test.runTest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/**
 * Exercises [RoomOfflineCache] against a real in-memory Room database
 * (ADR-0031). Robolectric supplies Android's SQLite so the read/write path runs
 * under `testDebugUnitTest` without an emulator.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class RoomOfflineCacheTest {
    private lateinit var database: JarvisDatabase
    private lateinit var cache: OfflineCache

    @Before
    fun setUp() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        database = Room.inMemoryDatabaseBuilder(context, JarvisDatabase::class.java)
            .allowMainThreadQueries()
            .build()
        cache = RoomOfflineCache(database.offlineCache())
    }

    @After
    fun tearDown() {
        database.close()
    }

    @Test
    fun transcriptWriteThenReadRoundTrips() = runTest {
        val messages = listOf(
            ChatMessage(id = "m1", role = ChatMessage.Role.User, text = "Hello"),
            ChatMessage(
                id = "m2",
                role = ChatMessage.Role.Assistant,
                text = "Hi there",
                actions = listOf(ConversationAction("a1", "logged water", "applied", undoable = true)),
            ),
        )

        cache.writeTranscript(messages, refreshedAt = 42L)

        val restored = cache.readTranscript()
        assertEquals(listOf("m1", "m2"), restored.map { it.id })
        assertEquals("Hello", restored[0].text)
        assertEquals("logged water", restored[1].actions.single().label)
    }

    @Test
    fun readTranscriptIsEmptyBeforeAnyWrite() = runTest {
        assertTrue(cache.readTranscript().isEmpty())
    }

    @Test
    fun aLaterWriteReplacesRatherThanAppends() = runTest {
        cache.writeTranscript(
            listOf(ChatMessage("m1", ChatMessage.Role.User, "first")),
            refreshedAt = 1L,
        )
        cache.writeTranscript(
            listOf(ChatMessage("m2", ChatMessage.Role.Assistant, "second")),
            refreshedAt = 2L,
        )

        assertEquals(listOf("m2"), cache.readTranscript().map { it.id })
    }

    @Test
    fun todayWriteThenReadRoundTrips() = runTest {
        val date = LocalDate.parse("2026-10-03")
        val slots = listOf(
            TodaySchedule.Slot("s1", "2026-10-03T09:00:00+00:00", "2026-10-03T10:30:00+00:00", "Deep work", "focus", "planned"),
        )
        val tasks = listOf(TodaySchedule.Task("t1", "Call amma", "personal"))

        cache.writeToday(slots, tasks, date, refreshedAt = 42L)

        val day = cache.readToday(date, OffsetDateTime.parse("2026-10-03T09:30:00+00:00"))
        assertEquals("Deep work", day?.now?.title)
        assertEquals("Call amma", day?.tasks?.single()?.title)
    }

    @Test
    fun readTodayIsNullWhenNothingWasCached() = runTest {
        assertNull(
            cache.readToday(
                LocalDate.parse("2026-10-03"),
                OffsetDateTime.parse("2026-10-03T12:00:00+00:00"),
            ),
        )
    }

    @Test
    fun readTodayIsNullWhenTheCachedDayIsStale() = runTest {
        val slots = listOf(
            TodaySchedule.Slot("s1", "2026-10-02T09:00:00+00:00", null, "Old", "focus", "planned"),
        )
        cache.writeToday(slots, emptyList(), LocalDate.parse("2026-10-02"), refreshedAt = 1L)

        assertNull(
            cache.readToday(
                LocalDate.parse("2026-10-03"),
                OffsetDateTime.parse("2026-10-03T12:00:00+00:00"),
            ),
        )
    }
}
