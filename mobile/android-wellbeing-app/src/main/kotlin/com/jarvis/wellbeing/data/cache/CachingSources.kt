package com.jarvis.wellbeing.data.cache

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
 * Read-through day source for the chat opening witness (ADR-0031): fetch today's
 * raw slots from the device-today route, cache them on success, and fall back to
 * the cached day when offline. The view is then built locally, so the witness
 * always matches what was fetched. A missing day still yields null.
 *
 * [fetchSlots] returns the same bare list the screen parses, so the cache holds
 * every slot the server sent rather than the subset a built view renders.
 */
class CachingDaySource(
    private val fetchSlots: suspend () -> List<TodaySchedule.Slot>,
    private val cache: OfflineCache,
    private val connectivity: ConnectivityMonitor,
    private val clock: () -> Long = System::currentTimeMillis,
    private val today: () -> LocalDate = LocalDate::now,
    private val now: () -> OffsetDateTime = OffsetDateTime::now,
) {
    /** Today's slots + built view for the witness, or null when none. */
    suspend fun load(): TodaySchedule.Today? {
        return try {
            val slots = fetchSlots()
            cache.writeToday(slots, deriveTasks(slots), today(), clock())
            TodaySchedule.buildView(slots, now())
        } catch (t: Throwable) {
            if (!connectivity.isOnline()) cache.readToday(today(), now()) else throw t
        }
    }

    private fun deriveTasks(slots: List<TodaySchedule.Slot>): List<TodaySchedule.Task> =
        slots.filter { it.type == "task" && it.status != "done" && it.status != "cancelled" }
            .map { TodaySchedule.Task(id = it.id, title = it.title, lifeArea = "personal") }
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
 * Read-through today source for the Today tab. The online fetch is written to
 * the cache; offline, the cached day for today's date is served. [fetchOnline]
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
            if (!connectivity.isOnline()) {
                return TodayLoad(day = cache.readToday(today(), now()), fromCache = true)
            }
            throw t
        }
    }
}
