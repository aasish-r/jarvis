package com.jarvis.wellbeing.data.cache

import com.jarvis.wellbeing.TodaySchedule
import com.jarvis.wellbeing.data.conversation.ChatMessage
import com.jarvis.wellbeing.data.conversation.ConversationException
import com.jarvis.wellbeing.data.conversation.ConversationThreadSource
import java.time.LocalDate
import java.time.OffsetDateTime
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The offline-selection rule (ADR-0031): a successful fetch refreshes the cache
 * and is served; when the network is down the last cached snapshot is served;
 * an online failure keeps its original meaning and is rethrown.
 */
class CachingSourcesTest {

    private val entry = ChatMessage(id = "cached", role = ChatMessage.Role.User, text = "cached hello")

    @Test
    fun successfulFetchWritesTheCacheAndServesFresh() = runTest {
        val cache = FakeCache(transcript = listOf(entry))
        val source = CachingConversationThreadSource(
            delegate = threadSource { listOf(ChatMessage("fresh", ChatMessage.Role.Assistant, "hi")) },
            cache = cache,
            connectivity = FakeConnectivity(online = true),
            clock = { 7L },
        )

        val loaded = source.loadThread()

        assertEquals(listOf("fresh"), loaded.map { it.id })
        assertEquals(listOf("fresh"), cache.transcript.map { it.id })
        assertEquals(7L, cache.transcriptRefreshedAt)
    }

    @Test
    fun offlineFetchServesTheCachedTranscript() = runTest {
        val cache = FakeCache(transcript = listOf(entry))
        val source = CachingConversationThreadSource(
            delegate = threadSource { throw ConversationException("no network") },
            cache = cache,
            connectivity = FakeConnectivity(online = false),
        )

        assertEquals(listOf("cached"), source.loadThread().map { it.id })
    }

    @Test
    fun onlineFailureIsRethrownAndDoesNotServeCache() = runTest {
        val cache = FakeCache(transcript = listOf(entry))
        val source = CachingConversationThreadSource(
            delegate = threadSource { throw ConversationException("500") },
            cache = cache,
            connectivity = FakeConnectivity(online = true),
        )

        val failure = runCatching { source.loadThread() }.exceptionOrNull()
        assertTrue(failure is ConversationException)
    }

    @Test
    fun offlineWithNothingCachedYieldsAnEmptyTranscript() = runTest {
        val source = CachingConversationThreadSource(
            delegate = threadSource { throw ConversationException("no network") },
            cache = FakeCache(),
            connectivity = FakeConnectivity(online = false),
        )

        assertTrue(source.loadThread().isEmpty())
    }

    @Test
    fun undoAlwaysGoesToTheNetwork() = runTest {
        val delegate = RecordingThreadSource()
        val source = CachingConversationThreadSource(
            delegate = delegate,
            cache = FakeCache(),
            connectivity = FakeConnectivity(online = false),
        )

        // Undo is a write, so it must reach the server even when "offline" here.
        runCatching { source.undo("a1") }
        assertEquals(listOf("a1"), delegate.undone)
    }

    @Test
    fun todayTabOfflineServesCachedDayAndFlagsIt() = runTest {
        val today = LocalDate.parse("2026-10-03")
        val cached = TodaySchedule.buildView(
            listOf(TodaySchedule.Slot("s1", "2026-10-03T09:00:00+00:00", null, "Deep work", "focus", "planned")),
            OffsetDateTime.parse("2026-10-03T10:00:00+00:00"),
        )
        val source = CachingTodaySource(
            fetchOnline = { throw ConversationException("no network") },
            cache = FakeCache(today = cached, todayDate = today),
            connectivity = FakeConnectivity(online = false),
            today = { today },
            now = { OffsetDateTime.parse("2026-10-03T10:00:00+00:00") },
        )

        val load = source.loadToday()
        assertTrue(load.fromCache)
        assertEquals("Deep work", load.day?.now?.title)
    }

    @Test
    fun todayTabOnlineFailureWithNothingCachedIsRethrown() = runTest {
        val source = CachingTodaySource(
            fetchOnline = { throw ConversationException("500") },
            cache = FakeCache(),
            connectivity = FakeConnectivity(online = true),
        )

        assertTrue(runCatching { source.loadToday() }.exceptionOrNull() is ConversationException)
    }

    @Test
    fun todayTabOnlineFailureServesTheCachedDayAndNeverWritesAnEmptyOne() = runTest {
        // #577 AC13: a 5xx while online is not an empty day.
        val today = LocalDate.parse("2026-10-03")
        val cached = TodaySchedule.buildView(
            listOf(TodaySchedule.Slot("s1", "2026-10-03T09:00:00+00:00", null, "Deep work", "focus", "planned")),
            OffsetDateTime.parse("2026-10-03T10:00:00+00:00"),
        )
        val cache = FakeCache(today = cached, todayDate = today)
        val source = CachingTodaySource(
            fetchOnline = { throw com.jarvis.wellbeing.TodayApi.HttpStatusException(503, "down") },
            cache = cache,
            connectivity = FakeConnectivity(online = true),
            today = { today },
            now = { OffsetDateTime.parse("2026-10-03T10:00:00+00:00") },
        )

        val load = source.loadToday()

        assertTrue(load.fromCache)
        assertEquals("Deep work", load.day?.now?.title)
        assertTrue(cache.slots.isEmpty())
    }

    @Test
    fun todayTabUnpairedIsRethrownEvenWithACachedDay() = runTest {
        val today = LocalDate.parse("2026-10-03")
        val cached = TodaySchedule.buildView(
            listOf(TodaySchedule.Slot("s1", "2026-10-03T09:00:00+00:00", null, "Deep work", "focus", "planned")),
            OffsetDateTime.parse("2026-10-03T10:00:00+00:00"),
        )
        val source = CachingTodaySource(
            fetchOnline = { throw com.jarvis.wellbeing.TodayApi.HttpStatusException(401, "unpaired") },
            cache = FakeCache(today = cached, todayDate = today),
            connectivity = FakeConnectivity(online = true),
            today = { today },
        )

        val error = runCatching { source.loadToday() }.exceptionOrNull()
        assertTrue(error is com.jarvis.wellbeing.TodayApi.HttpStatusException)
    }

    @Test
    fun todayTabOnlineFetchIsCached() = runTest {
        val today = LocalDate.parse("2026-10-03")
        val cache = FakeCache()
        val slots = listOf(
            TodaySchedule.Slot("s1", "2026-10-03T09:00:00+00:00", null, "Deep work", "focus", "planned"),
        )
        val source = CachingTodaySource(
            fetchOnline = { TodayFetch(slots, emptyList(), emptyList()) },
            cache = cache,
            connectivity = FakeConnectivity(online = true),
            today = { today },
            now = { OffsetDateTime.parse("2026-10-03T10:00:00+00:00") },
        )

        val load = source.loadToday()

        assertFalse(load.fromCache)
        assertEquals(listOf("s1"), cache.slots.map { it.id })
    }

    @Test
    fun todayTabOnlineFetchRendersQuotaCardsButNeverCachesThem() = runTest {
        val today = LocalDate.parse("2026-10-03")
        val now = OffsetDateTime.parse("2026-10-03T10:00:00+00:00")
        val cache = FakeCache()
        val slots = listOf(
            TodaySchedule.Slot("s1", "2026-10-03T09:00:00+00:00", null, "Deep work", "focus", "planned"),
        )
        val quotas = listOf(
            TodaySchedule.Quota(
                seriesId = "q1",
                title = "Work out",
                progressLabel = "1 of 3 this week · 2 left",
                cadenceLabel = "3 times a week",
            ),
        )
        val online = CachingTodaySource(
            fetchOnline = { TodayFetch(slots, emptyList(), quotas) },
            cache = cache,
            connectivity = FakeConnectivity(online = true),
            today = { today },
            now = { now },
        )

        val fresh = online.loadToday()
        assertFalse(fresh.fromCache)
        assertEquals(listOf("q1"), fresh.day?.quotas?.map { it.seriesId })

        // The cache wrote slots/tasks only; the offline day carries no quota
        // card, because a quota is live derived state and Log it is a write.
        val offline = CachingTodaySource(
            fetchOnline = { throw ConversationException("no network") },
            cache = cache,
            connectivity = FakeConnectivity(online = false),
            today = { today },
            now = { now },
        )
        val cached = offline.loadToday()
        assertTrue(cached.fromCache)
        assertEquals("s1", cached.day?.now?.id)
        assertTrue(cached.day?.quotas?.isEmpty() == true)
    }

    // --- fakes -------------------------------------------------------------

    private fun threadSource(load: suspend () -> List<ChatMessage>): ConversationThreadSource =
        object : ConversationThreadSource {
            override suspend fun loadThread(): List<ChatMessage> = load()
            override suspend fun undo(actionId: String) = Unit
        }

    private class RecordingThreadSource : ConversationThreadSource {
        val undone = mutableListOf<String>()
        override suspend fun loadThread(): List<ChatMessage> = emptyList()
        override suspend fun undo(actionId: String) {
            undone += actionId
        }
    }

    private class FakeConnectivity(private val online: Boolean) : ConnectivityMonitor {
        override fun isOnline(): Boolean = online
        override fun onlineFlow(): Flow<Boolean> = flowOf(online)
    }

    /** In-memory [OfflineCache] so selection logic is testable without Room. */
    private class FakeCache(
        var transcript: List<ChatMessage> = emptyList(),
        var today: TodaySchedule.Today? = null,
        private val todayDate: LocalDate? = null,
    ) : OfflineCache {
        var transcriptRefreshedAt: Long? = null
        var slots: List<TodaySchedule.Slot> = emptyList()
        var tasks: List<TodaySchedule.Task> = emptyList()
        private var writtenDate: LocalDate? = null

        override suspend fun readTranscript(): List<ChatMessage> = transcript

        override suspend fun writeTranscript(messages: List<ChatMessage>, refreshedAt: Long) {
            transcript = messages
            transcriptRefreshedAt = refreshedAt
        }

        override suspend fun readToday(date: LocalDate, now: OffsetDateTime): TodaySchedule.Today? {
            today?.takeIf { todayDate == date }?.let { return it }
            if (writtenDate != date) return null
            return TodaySchedule.buildView(slots, tasks, now)
        }

        override suspend fun writeToday(
            slots: List<TodaySchedule.Slot>,
            tasks: List<TodaySchedule.Task>,
            date: LocalDate,
            refreshedAt: Long,
        ) {
            this.slots = slots
            this.tasks = tasks
            this.writtenDate = date
        }
    }
}
