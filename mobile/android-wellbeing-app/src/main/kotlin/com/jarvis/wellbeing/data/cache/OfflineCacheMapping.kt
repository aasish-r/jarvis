package com.jarvis.wellbeing.data.cache

import com.jarvis.wellbeing.TodaySchedule
import com.jarvis.wellbeing.data.conversation.ChatMessage
import com.jarvis.wellbeing.data.conversation.ConversationAction
import com.jarvis.wellbeing.data.conversation.ViewComponent
import java.time.LocalDate
import org.json.JSONArray
import org.json.JSONObject

/**
 * The read-only offline cache's translation layer (ADR-0031): turns the models
 * the screens render into Room rows and back. Pure JSON/column mapping, so the
 * round-trip is unit-testable without a database.
 *
 * The cache never holds user-authored state: a [ChatMessage] here always came
 * from a successful `GET /api/conversation`, and a [TodaySchedule.Today] from
 * the device-today routes. Optimistic turns and pending attachments are
 * deliberately absent — they require the network, so they are never cached.
 */
object OfflineCacheMapping {

    /** The JSON keys the wire model uses, so re-reads stay wire-shaped. */
    private const val ROLE_USER = "user"
    private const val ROLE_ASSISTANT = "assistant"

    /** Serialize the transcript, preserving order via the list index. */
    fun toMessageEntities(messages: List<ChatMessage>): List<CachedMessageEntity> =
        messages.mapIndexed { index, message ->
            CachedMessageEntity(
                id = message.id,
                role = if (message.role == ChatMessage.Role.User) ROLE_USER else ROLE_ASSISTANT,
                text = message.text,
                actionsJson = actionsToJson(message.actions).toString(),
                viewsJson = viewsToJson(message.viewComponents).toString(),
                createdAt = message.createdAt?.toString(),
                position = index,
            )
        }

    /**
     * Rebuild the transcript. A row whose role is unrecognised (or whose stored
     * JSON no longer parses) is skipped quietly, mirroring the tolerant wire
     * parser: one corrupt row must not blank the cached thread.
     */
    fun toMessages(rows: List<CachedMessageEntity>): List<ChatMessage> =
        rows.mapNotNull { row -> toMessage(row) }

    private fun toMessage(row: CachedMessageEntity): ChatMessage? {
        val role = when (row.role) {
            ROLE_USER -> ChatMessage.Role.User
            ROLE_ASSISTANT -> ChatMessage.Role.Assistant
            else -> return null
        }
        return ChatMessage(
            id = row.id,
            role = role,
            text = row.text,
            actions = actionsFromJson(row.actionsJson),
            viewComponents = viewsFromJson(row.viewsJson),
            createdAt = runCatching {
                row.createdAt?.let(java.time.OffsetDateTime::parse)
            }.getOrNull(),
        )
    }

    /** Serialize today's slots, preserving order via the list index. */
    fun toSlotEntities(slots: List<TodaySchedule.Slot>): List<CachedSlotEntity> =
        slots.mapIndexed { index, slot ->
            CachedSlotEntity(
                id = slot.id,
                startsAt = slot.startsAt,
                endsAt = slot.endsAt,
                title = slot.title,
                type = slot.type,
                status = slot.status,
                position = index,
            )
        }

    fun toSlots(rows: List<CachedSlotEntity>): List<TodaySchedule.Slot> =
        rows.map { row ->
            TodaySchedule.Slot(
                id = row.id,
                startsAt = row.startsAt,
                endsAt = row.endsAt,
                title = row.title,
                type = row.type,
                status = row.status,
            )
        }

    /** Serialize today's tasks, preserving order via the list index. */
    fun toTaskEntities(tasks: List<TodaySchedule.Task>): List<CachedTaskEntity> =
        tasks.mapIndexed { index, task ->
            CachedTaskEntity(
                id = task.id,
                title = task.title,
                lifeArea = task.lifeArea,
                status = task.status,
                priority = task.priority,
                position = index,
            )
        }

    fun toTasks(rows: List<CachedTaskEntity>): List<TodaySchedule.Task> =
        rows.map { row ->
            TodaySchedule.Task(
                id = row.id,
                title = row.title,
                lifeArea = row.lifeArea,
                status = row.status,
                priority = row.priority,
            )
        }

    /**
     * Rebuild today's view for [date] from cached rows. Returns null when the
     * cached day is not [date] (or is absent), so a stale yesterday snapshot is
     * never mislabelled as today — the schedule is dated, unlike the transcript.
     */
    fun toToday(
        slots: List<CachedSlotEntity>,
        tasks: List<CachedTaskEntity>,
        meta: CacheMetaEntity?,
        date: LocalDate,
        now: java.time.OffsetDateTime,
    ): TodaySchedule.Today? {
        if (meta?.date != date.toString()) return null
        return TodaySchedule.buildView(toSlots(slots), toTasks(tasks), now)
    }

    private fun actionsToJson(actions: List<ConversationAction>): JSONArray {
        val array = JSONArray()
        for (action in actions) {
            array.put(
                JSONObject()
                    .put("id", action.id)
                    .put("label", action.label)
                    .put("status", action.status)
                    .put("undoable", action.undoable),
            )
        }
        return array
    }

    private fun actionsFromJson(json: String): List<ConversationAction> {
        val array = runCatching { JSONArray(json) }.getOrNull() ?: return emptyList()
        val out = ArrayList<ConversationAction>(array.length())
        for (i in 0 until array.length()) {
            val row = array.optJSONObject(i) ?: continue
            val id = row.optString("id")
            if (id.isEmpty()) continue
            out.add(
                ConversationAction(
                    id = id,
                    label = row.optString("label"),
                    status = row.optString("status", "applied"),
                    undoable = row.optBoolean("undoable", false),
                ),
            )
        }
        return out
    }

    private fun viewsToJson(views: List<ViewComponent>): JSONArray {
        val array = JSONArray()
        for (view in views) {
            array.put(
                JSONObject()
                    .put("component_id", view.componentId)
                    .put("title", view.title)
                    .put("params", paramsToJson(view.params)),
            )
        }
        return array
    }

    private fun viewsFromJson(json: String): List<ViewComponent> {
        val array = runCatching { JSONArray(json) }.getOrNull() ?: return emptyList()
        val out = ArrayList<ViewComponent>(array.length())
        for (i in 0 until array.length()) {
            val row = array.optJSONObject(i) ?: continue
            ViewComponent.fromJson(row)?.let(out::add)
        }
        return out
    }

    /**
     * Reconstruct the `params` object from the in-memory map. Values are the raw
     * JSON types [ViewComponent.fromJson] stored (`JSONObject`, `JSONArray`,
     * `String`, numbers, booleans, null), so this is a straight copy back.
     */
    private fun paramsToJson(params: Map<String, Any?>): JSONObject {
        val json = JSONObject()
        for ((key, value) in params) json.put(key, value ?: JSONObject.NULL)
        return json
    }
}
