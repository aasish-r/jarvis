package com.jarvis.wellbeing.data.cache

import android.content.Context
import androidx.room.Room
import com.jarvis.wellbeing.TodaySchedule
import com.jarvis.wellbeing.data.conversation.ChatMessage
import java.time.LocalDate
import java.time.OffsetDateTime

/**
 * The read-only offline cache (ADR-0031): the recent Conversation transcript and
 * today's schedule, persisted in Room so airplane mode can show the last known
 * state. It is a cache, not a store — [writeTranscript] and [writeToday] only
 * follow a successful network fetch, and there is no outbound queue.
 */
interface OfflineCache {
    /** The last cached transcript, oldest first; empty when nothing was cached. */
    suspend fun readTranscript(): List<ChatMessage>

    /** Replace the cached transcript after a successful fetch. */
    suspend fun writeTranscript(messages: List<ChatMessage>, refreshedAt: Long)

    /**
     * Today's cached schedule for [date], or null when the cache holds no day
     * for [date]. A stale yesterday snapshot yields null rather than being
     * mislabelled as today.
     */
    suspend fun readToday(
        date: LocalDate,
        now: OffsetDateTime,
    ): TodaySchedule.Today?

    /** Replace the cached schedule after a successful fetch. */
    suspend fun writeToday(
        slots: List<TodaySchedule.Slot>,
        tasks: List<TodaySchedule.Task>,
        date: LocalDate,
        refreshedAt: Long,
    )
}

/** Room-backed [OfflineCache]. */
class RoomOfflineCache(private val dao: OfflineCacheDao) : OfflineCache {
    override suspend fun readTranscript(): List<ChatMessage> =
        OfflineCacheMapping.toMessages(dao.messages())

    override suspend fun writeTranscript(messages: List<ChatMessage>, refreshedAt: Long) {
        dao.replaceTranscript(OfflineCacheMapping.toMessageEntities(messages), refreshedAt)
    }

    override suspend fun readToday(date: LocalDate, now: OffsetDateTime): TodaySchedule.Today? =
        OfflineCacheMapping.toToday(
            slots = dao.slots(),
            tasks = dao.tasks(),
            meta = dao.meta(CacheMetaEntity.TODAY_KEY),
            date = date,
            now = now,
        )

    override suspend fun writeToday(
        slots: List<TodaySchedule.Slot>,
        tasks: List<TodaySchedule.Task>,
        date: LocalDate,
        refreshedAt: Long,
    ) {
        dao.replaceToday(
            slots = OfflineCacheMapping.toSlotEntities(slots),
            tasks = OfflineCacheMapping.toTaskEntities(tasks),
            date = date.toString(),
            refreshedAt = refreshedAt,
        )
    }
}

/**
 * Builds the app's single [OfflineCache] over the Room database. The DB is
 * created once per process; a single-user, read-only cache needs no migration
 * strategy beyond `fallbackToDestructiveMigration`, which simply drops and
 * rebuilds a cache that can always be re-fetched.
 */
object OfflineCacheProvider {
    @Volatile
    private var instance: OfflineCache? = null

    fun get(context: Context): OfflineCache = instance ?: synchronized(this) {
        instance ?: build(context.applicationContext).also { instance = it }
    }

    private fun build(context: Context): OfflineCache {
        val database = Room.databaseBuilder(context, JarvisDatabase::class.java, JarvisDatabase.NAME)
            .fallbackToDestructiveMigration(dropAllTables = true)
            .build()
        return RoomOfflineCache(database.offlineCache())
    }
}
