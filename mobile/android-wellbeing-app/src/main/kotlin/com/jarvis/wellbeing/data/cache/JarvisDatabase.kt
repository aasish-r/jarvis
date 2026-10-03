package com.jarvis.wellbeing.data.cache

import androidx.room.Dao
import androidx.room.Database
import androidx.room.RoomDatabase
import androidx.room.Transaction
import androidx.room.Query
import androidx.room.Upsert

/**
 * The read-only offline cache's data access (ADR-0031).
 *
 * Writes only ever replace a slice wholesale after a successful network fetch —
 * [replaceTranscript] and [replaceToday] each run in one transaction so a
 * reader never sees a half-updated day. Reads serve the last snapshot back.
 */
@Dao
interface OfflineCacheDao {
    @Query("SELECT * FROM cached_messages ORDER BY position ASC")
    suspend fun messages(): List<CachedMessageEntity>

    @Query("SELECT * FROM cached_slots ORDER BY position ASC")
    suspend fun slots(): List<CachedSlotEntity>

    @Query("SELECT * FROM cached_tasks ORDER BY position ASC")
    suspend fun tasks(): List<CachedTaskEntity>

    @Query("SELECT * FROM cache_meta WHERE key = :key")
    suspend fun meta(key: String): CacheMetaEntity?

    @Upsert
    suspend fun upsertMessages(messages: List<CachedMessageEntity>)

    @Upsert
    suspend fun upsertSlots(slots: List<CachedSlotEntity>)

    @Upsert
    suspend fun upsertTasks(tasks: List<CachedTaskEntity>)

    @Upsert
    suspend fun upsertMeta(meta: CacheMetaEntity)

    @Query("DELETE FROM cached_messages")
    suspend fun clearMessages()

    @Query("DELETE FROM cached_slots")
    suspend fun clearSlots()

    @Query("DELETE FROM cached_tasks")
    suspend fun clearTasks()

    /**
     * Replace the whole transcript with [messages] in one transaction. The
     * server thread is the source of truth, so the cache is swapped rather than
     * merged — a message deleted server-side must not linger here.
     */
    @Transaction
    suspend fun replaceTranscript(messages: List<CachedMessageEntity>, refreshedAt: Long) {
        clearMessages()
        if (messages.isNotEmpty()) upsertMessages(messages)
        upsertMeta(CacheMetaEntity(CacheMetaEntity.TRANSCRIPT_KEY, refreshedAt, date = null))
    }

    /** Replace today's slots + tasks and stamp the cached day in one transaction. */
    @Transaction
    suspend fun replaceToday(
        slots: List<CachedSlotEntity>,
        tasks: List<CachedTaskEntity>,
        date: String,
        refreshedAt: Long,
    ) {
        clearSlots()
        clearTasks()
        if (slots.isNotEmpty()) upsertSlots(slots)
        if (tasks.isNotEmpty()) upsertTasks(tasks)
        upsertMeta(CacheMetaEntity(CacheMetaEntity.TODAY_KEY, refreshedAt, date))
    }
}

/**
 * The app's single Room database. Version 1 carries the four read-only cache
 * tables; no destructive migration policy is needed yet because nothing here is
 * authored on-device, so a dropped-and-rebuilt cache is always safe (ADR-0031).
 *
 * The schema is not exported: this cache holds no on-device writes to migrate,
 * and `fallbackToDestructiveMigration` simply re-fetches, so the generated
 * schema JSON would be noise.
 */
@Database(
    entities = [
        CachedMessageEntity::class,
        CachedSlotEntity::class,
        CachedTaskEntity::class,
        CacheMetaEntity::class,
    ],
    version = 1,
    exportSchema = false,
)
abstract class JarvisDatabase : RoomDatabase() {
    abstract fun offlineCache(): OfflineCacheDao

    companion object {
        const val NAME = "jarvis-offline-cache.db"
    }
}
