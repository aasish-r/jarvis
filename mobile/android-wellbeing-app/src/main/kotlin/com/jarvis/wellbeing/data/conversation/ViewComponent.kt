package com.jarvis.wellbeing.data.conversation

import org.json.JSONArray
import org.json.JSONObject

/**
 * One View Component the Assistant rendered in a turn, mirroring the server's
 * `ViewReference` (`backend/app/ai/capabilities/contract.py`): an id, a title,
 * and the typed `params` payload the component renders from.
 *
 * ADR-0030: mobile renders a core subset (TaskList, Planner, Confirmation)
 * natively and everything else as a quiet "Open web app" fallback. The card
 * travels with the assistant message, so a reload rebuilds it from the
 * persisted `view_references` just as the live `view` SSE event does.
 */
data class ViewComponent(
    val componentId: String,
    val title: String,
    val params: Map<String, Any?> = emptyMap(),
) {
    companion object {
        /**
         * Parse one `ViewReference` object. A row missing an id is not a card we
         * can render or act on, so it yields null and the caller skips it.
         */
        fun fromJson(json: JSONObject): ViewComponent? {
            val id = json.optString("component_id")
            if (id.isEmpty()) return null
            return ViewComponent(
                componentId = id,
                title = json.optString("title"),
                params = json.optJSONObject("params").toMap(),
            )
        }
    }
}

/**
 * How a request asks mobile to render a component (ADR-0030). Only the core
 * three get a native card; anything else is [Fallback].
 */
enum class ComponentKind { TaskList, Planner, Confirmation, Fallback }

/**
 * Route a component id to its native renderer. Pure so the routing is testable
 * without Compose; the id list mirrors the backend registry
 * (`backend/app/ai/capabilities/views.py`) for the task views plus the two
 * planner/confirmation ids.
 */
object ViewComponentRouting {
    /** Every component id that renders as the interactive task list. */
    val TASK_LIST_IDS = setOf("tasks.list", "tasks.today", "tasks.board", "tasks.backlog")

    /** The proposed-day-plan id. */
    const val PLANNER_ID = "planner.dayPlan"

    /** The staged-destructive confirmation id (backend `CONFIRMATION_COMPONENT_ID`). */
    const val CONFIRMATION_ID = "assistant.confirmation"

    fun kindOf(componentId: String): ComponentKind = when (componentId) {
        in TASK_LIST_IDS -> ComponentKind.TaskList
        PLANNER_ID -> ComponentKind.Planner
        CONFIRMATION_ID -> ComponentKind.Confirmation
        else -> ComponentKind.Fallback
    }
}

/** One task row of a TaskList card (`TaskListViewItem` on the wire). */
data class TaskListItem(
    val id: String,
    val title: String,
    val status: String? = null,
    val priority: Int? = null,
    val lifeArea: String? = null,
    val dueDate: String? = null,
    val scheduledDate: String? = null,
) {
    /** True once the row is complete, so it renders struck-through and dimmed. */
    val isDone: Boolean get() = status == "done" || status == "completed"

    /** The life-area chip label, or null when the task has none. */
    val lifeAreaLabel: String?
        get() = lifeArea?.takeIf { it.isNotBlank() }

    companion object {
        fun fromJson(json: JSONObject): TaskListItem? {
            val id = json.optString("id")
            if (id.isEmpty()) return null
            return TaskListItem(
                id = id,
                title = json.optString("title"),
                status = json.optStringOrNull("status"),
                priority = if (json.isNull("priority")) null else json.optInt("priority"),
                lifeArea = json.optStringOrNull("life_area"),
                dueDate = json.optStringOrNull("due_date"),
                scheduledDate = json.optStringOrNull("scheduled_date"),
            )
        }
    }
}

/** Read the `tasks` array of a TaskList payload, skipping malformed rows. */
fun viewComponentTaskItems(params: Map<String, Any?>): List<TaskListItem> {
    val array = params.toJsonArray("tasks") ?: return emptyList()
    val out = ArrayList<TaskListItem>(array.length())
    for (i in 0 until array.length()) {
        val row = array.optJSONObject(i) ?: continue
        TaskListItem.fromJson(row)?.let(out::add)
    }
    return out
}

/** One proposed block of a Planner card. */
data class PlannedBlock(
    val startsAt: String,
    val endsAt: String,
    val blockType: String,
    val lifeArea: String? = null,
    val effortCategory: String? = null,
    val taskIds: List<String> = emptyList(),
    val reasoning: String? = null,
) {
    companion object {
        fun fromJson(json: JSONObject): PlannedBlock? {
            val start = json.optString("starts_at")
            if (start.isEmpty()) return null
            return PlannedBlock(
                startsAt = start,
                endsAt = json.optString("ends_at"),
                blockType = json.optString("block_type", "focus"),
                lifeArea = json.optStringOrNull("life_area"),
                effortCategory = json.optStringOrNull("effort_category"),
                taskIds = json.optJSONArray("task_ids").toStringList(),
                reasoning = json.optStringOrNull("reasoning"),
            )
        }
    }
}

/** The Planner payload: the proposal's blocks plus the task-title lookup. */
data class DayPlan(
    val date: String,
    val blocks: List<PlannedBlock>,
    val planSummary: String? = null,
    val taskTitles: Map<String, String> = emptyMap(),
) {
    companion object {
        /** Read the Planner card out of a `planner.dayPlan` params map. */
        fun from(params: Map<String, Any?>): DayPlan {
            val proposal = params.toJsonObject("proposal")
            val blocks = proposal?.optJSONArray("blocks").toPlannedBlocks()
            return DayPlan(
                date = (params["date"] as? String).orEmpty(),
                blocks = blocks,
                planSummary = proposal?.optStringOrNull("plan_summary"),
                taskTitles = params.toJsonObject("task_titles").toStringMap(),
            )
        }
    }

    /** The label for a block: its attached task titles, else a humanized type. */
    fun labelFor(block: PlannedBlock): String {
        val titles = block.taskIds.mapNotNull { taskTitles[it] }.filter { it.isNotBlank() }
        return titles.joinToString(", ").ifBlank { humanizeBlockType(block.blockType) }
    }

    /**
     * The `planner.create_slot` params for a block, or null when the block has
     * no times. Mirrors the web's `blockToSlotRequest`: the proposal's `HH:MM`
     * times are anchored to the plan's date, and the slot is sourced as `ai`.
     */
    fun createSlotParams(index: Int): JSONObject? {
        val block = blocks.getOrNull(index) ?: return null
        if (date.isBlank() || block.startsAt.isBlank() || block.endsAt.isBlank()) return null
        return JSONObject()
            .put("block_type", block.blockType)
            .put("starts_at", "${date}T${block.startsAt}:00")
            .put("ends_at", "${date}T${block.endsAt}:00")
            .put("source", "ai")
            .put("life_area", block.lifeArea ?: "personal")
            .put("task_ids", JSONArray(block.taskIds))
            .apply { block.effortCategory?.let { put("effort_category", it) } }
    }
}

/**
 * One affected record the confirmation card lists by name (`ConfirmationItem`
 * on the wire, #145): the record's `id` and its human `label` (a task title).
 */
data class ConfirmationItem(
    val id: String,
    val label: String,
) {
    companion object {
        /** A row without a label has nothing to show, so it yields null. */
        fun fromJson(json: JSONObject): ConfirmationItem? {
            val label = json.optString("label").takeIf { it.isNotBlank() } ?: return null
            return ConfirmationItem(id = json.optString("id"), label = label)
        }
    }
}

/**
 * The Confirmation payload: the staged action's id, its human summary, and the
 * affected records the card itemises under the summary (mockup B4, #145/#148).
 */
data class ConfirmationPayload(
    val pendingActionId: String,
    val capability: String? = null,
    val summary: String? = null,
    val items: List<ConfirmationItem> = emptyList(),
) {
    companion object {
        fun from(params: Map<String, Any?>, fallbackId: String = ""): ConfirmationPayload {
            val id = (params["pending_action_id"] as? String).orEmpty().ifBlank { fallbackId }
            return ConfirmationPayload(
                pendingActionId = id,
                capability = (params["capability"] as? String)?.takeIf { it.isNotBlank() },
                summary = (params["summary"] as? String)?.takeIf { it.isNotBlank() },
                items = viewComponentConfirmationItems(params),
            )
        }
    }
}

/** Read the `items` array of a Confirmation payload, skipping malformed rows. */
fun viewComponentConfirmationItems(params: Map<String, Any?>): List<ConfirmationItem> {
    val array = params.toJsonArray("items") ?: return emptyList()
    val out = ArrayList<ConfirmationItem>(array.length())
    for (i in 0 until array.length()) {
        val row = array.optJSONObject(i) ?: continue
        ConfirmationItem.fromJson(row)?.let(out::add)
    }
    return out
}

/** Turn `focus_block`/`deep_work` into "Focus block" for a planner row chip. */
fun humanizeBlockType(value: String): String =
    value.replace('_', ' ')
        .replaceFirstChar { it.uppercase() }

/** The life-area chip label for `work`/`personal`, or null for anything else. */
fun lifeAreaLabel(lifeArea: String?): String? = when (lifeArea?.lowercase()) {
    "work" -> "Work"
    "personal" -> "Personal"
    null, "" -> null
    else -> lifeArea.replaceFirstChar { it.uppercase() }
}

private fun JSONObject?.toMap(): Map<String, Any?> {
    if (this == null) return emptyMap()
    val out = LinkedHashMap<String, Any?>()
    for (key in keys()) out[key] = get(key)
    return out
}

private fun JSONObject?.toStringMap(): Map<String, String> {
    if (this == null) return emptyMap()
    val out = LinkedHashMap<String, String>()
    for (key in keys()) optString(key).takeIf { it.isNotBlank() }?.let { out[key] = it }
    return out
}

private fun Map<String, Any?>.toJsonObject(key: String): JSONObject? = this[key] as? JSONObject

private fun Map<String, Any?>.toJsonArray(key: String): JSONArray? = this[key] as? JSONArray

private fun JSONArray?.toPlannedBlocks(): List<PlannedBlock> {
    if (this == null) return emptyList()
    val out = ArrayList<PlannedBlock>(length())
    for (i in 0 until length()) {
        val row = optJSONObject(i) ?: continue
        PlannedBlock.fromJson(row)?.let(out::add)
    }
    return out
}

private fun JSONArray?.toStringList(): List<String> {
    if (this == null) return emptyList()
    val out = ArrayList<String>(length())
    for (i in 0 until length()) {
        if (isNull(i)) continue
        val value = opt(i)
        if (value is String && value.isNotEmpty()) out.add(value)
    }
    return out
}

private fun JSONObject.optStringOrNull(key: String): String? {
    if (!has(key) || isNull(key)) return null
    return optString(key).takeIf { it.isNotBlank() }
}
