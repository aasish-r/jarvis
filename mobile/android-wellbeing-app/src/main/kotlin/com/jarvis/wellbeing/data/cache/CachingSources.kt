package com.jarvis.wellbeing.data.cache

import com.jarvis.wellbeing.TodayApi
import com.jarvis.wellbeing.TodaySchedule
import com.jarvis.wellbeing.data.conversation.ChatMessage
import com.jarvis.wellbeing.data.conversation.ConversationThreadSource
import java.time.LocalDate
import java.time.OffsetDateTime

/**
 * Read-through transcript source (ADR-0031). A successful device-token fetch is
 * written to [cache]; when the network is unavailable the last cached
 * transcript is served instead of an empty screen. Any other failure (an
 * unpaired `401`, a server error while online) is rethrown so the existing
 * quiet-failure behaviour is unchanged.
 *
 * Undo is a write and stays network-only: it is forwarded untouched.
 */
class CachingConversationThreadSource(
    private val delegate: ConversationThreadSource,
    private val cache: OfflineCache,
    private val connectivity: ConnectivityMonitor,
    private val clock: () -> Long = System::currentTimeMillis,
) : ConversationThreadSource {

    override suspend fun loadThread(): List<ChatMessage> {
        return try {
            val messages = delegate.loadThread()
            cache.writeTranscript(messages, clock())
            messages
        } catch (t: Throwable) {
            // Offline: serve the cached thread. Online failures keep their
            // original meaning (unpaired, server error) and are rethrown.
            if (!connectivity.isOnline()) cache.readTranscript() else throw t
        }
    }

    override suspend fun undo(actionId: String) = delegate.undo(actionId)
}

/**
 * The result of loading today for the Today tab: the rendered day (or null when
 * there is nothing to show) and whether it was served from the cache, so the
 * screen can show a quiet offline note rather than an empty day.
 */
data class TodayLoad(
    val day: TodaySchedule.Today?,
    val fromCache: Boolean,
)

/**
 * What one online day fetch returns: today's slots, tasks due, and the period's
 * quota cards (#279). The quotas are live derived state — they are placed on the
 * day but never written to the cache (ADR-0031 stays read-only).
 */
data class TodayFetch(
    val slots: List<TodaySchedule.Slot>,
    val tasks: List<TodaySchedule.Task>,
    val quotas: List<TodaySchedule.Quota>,
)

/** Loads today's schedule for the Today tab, caching it on success (ADR-0031). */
interface TodaySource {
    suspend fun loadToday(): TodayLoad
}

/**
 * Read-through today source for Home and Chat (one day cache, #577). The online
 * fetch is written to the cache only when it succeeded; any failed fetch other
 * than a `401` serves the cached day for today's date. [fetchOnline]
 * returns the raw slot + task + quota lists (so the screen keeps its per-route
 * degradation and `401` handling); this wrapper owns the caching. Quotas are
 * never cached — the offline day carries cached slots/tasks only.
 */
class CachingTodaySource(
    private val fetchOnline: suspend () -> TodayFetch,
    private val cache: OfflineCache,
    private val connectivity: ConnectivityMonitor,
    private val clock: () -> Long = System::currentTimeMillis,
    private val today: () -> LocalDate = LocalDate::now,
    private val now: () -> OffsetDateTime = OffsetDateTime::now,
) : TodaySource {

    override suspend fun loadToday(): TodayLoad {
        return try {
            val fetch = fetchOnline()
            cache.writeToday(fetch.slots, fetch.tasks, today(), clock())
            TodayLoad(
                day = TodaySchedule.buildView(fetch.slots, fetch.tasks, fetch.quotas, now()),
                fromCache = false,
            )
        } catch (t: Throwable) {
            // An unpaired phone must not keep showing a day (#577 AC13).
            if (t is TodayApi.HttpStatusException && t.statusCode == 401) throw t
            // Any other failure (offline, a 5xx, a timeout) serves the cached day,
            // and never writes: a failed read is not an empty day.
            val cached = cache.readToday(today(), now())
            if (cached != null || !connectivity.isOnline()) {
                return TodayLoad(day = cached, fromCache = true)
            }
            throw t
        }
    }
}

/**
 * Fetch today's slots, tasks due and quota cards with the device token. Both
 * reads must succeed: a failure (including a `401`) propagates, so
 * [CachingTodaySource] serves the cached day instead of caching a half-empty
 * one (#577 AC13). Blocking; call off the main thread.
 */
fun fetchTodayOnline(prefs: android.content.SharedPreferences): TodayFetch {
    val slots = TodaySchedule.parse(TodayApi.getToday(prefs))
    val board = TodaySchedule.parseTaskBoard(TodayApi.getHomeTasks(prefs))
    return TodayFetch(slots = slots, tasks = board.tasks, quotas = board.quotas)
}

/** The one day source Home and Chat share (Chat's old day source is gone). */
fun todaySourceFor(context: android.content.Context): CachingTodaySource {
    val app = context.applicationContext
    val prefs = app.getSharedPreferences(com.jarvis.wellbeing.WellbeingSync.PREFS_NAME, android.content.Context.MODE_PRIVATE)
    return CachingTodaySource(
        fetchOnline = { kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { fetchTodayOnline(prefs) } },
        cache = OfflineCacheProvider.get(app),
        connectivity = AndroidConnectivityMonitor(app),
    )
}
