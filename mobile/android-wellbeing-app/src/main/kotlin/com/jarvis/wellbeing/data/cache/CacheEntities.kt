package com.jarvis.wellbeing.data.cache

import androidx.room.Entity
import androidx.room.PrimaryKey

/**
 * One cached Conversation message (ADR-0031). The read-only offline cache keeps
 * the recent transcript so airplane mode can show the last known thread; there
 * is no outbound queue and actions never originate here.
 *
 * [actionsJson] and [viewsJson] store the wire-shaped JSON arrays (an
 * `ActionOut` list and a `ViewReference` list) so [OfflineCache] round-trips the
 * same models the live fetch parses, without a hand-written column per field.
 * [position] preserves server order because the message id is not sortable.
 */
@Entity(tableName = "cached_messages")
data class CachedMessageEntity(
    @PrimaryKey val id: String,
    val role: String,
    val text: String,
    val actionsJson: String,
    val viewsJson: String,
    val createdAt: String?,
    val position: Int,
)

/**
 * One cached calendar slot for today's schedule (ADR-0031). [position] keeps
 * the server's ordering so the Now / Upcoming split renders as fetched.
 */
@Entity(tableName = "cached_slots")
data class CachedSlotEntity(
    @PrimaryKey val id: String,
    val startsAt: String,
    val endsAt: String?,
    val title: String,
    val type: String,
    val status: String,
    val position: Int,
)

/** One cached task due today (ADR-0031), keyed by the task id. */
@Entity(tableName = "cached_tasks")
data class CachedTaskEntity(
    @PrimaryKey val id: String,
    val title: String,
    val lifeArea: String,
    val status: String,
    val priority: Int,
    val position: Int,
)

/**
 * A single row recording when each cache slice was last refreshed. Today's day
 * is dated, so the read path can refuse to serve yesterday's schedule as
 * "today" even though the cache is otherwise read-only.
 */
@Entity(tableName = "cache_meta")
data class CacheMetaEntity(
    @PrimaryKey val key: String,
    val refreshedAt: Long,
    val date: String?,
) {
    companion object {
        const val TRANSCRIPT_KEY = "transcript"
        const val TODAY_KEY = "today"
    }
}
